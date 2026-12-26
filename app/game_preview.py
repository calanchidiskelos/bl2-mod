"""Window-only fallback for clients displaying the Monitor window in isolation.

Runs in a separate process. Windows Graphics Capture reads only the already
validated BL2 HWND, never a display. The native surface remains interactive.
The preview is a bounded stream of PPM frames in memory, with no image files.
"""
from contextlib import ExitStack
import ctypes as ct
from uuid import UUID

_P = ct.c_void_p
_U = ct.c_uint32
_BGRA = 87  # DXGI_FORMAT_B8G8R8A8_UNORM


class _Size(ct.Structure):
    _fields_ = [("width", _U), ("height", _U)]


class _Mapped(ct.Structure):
    _fields_ = [("data", _P), ("pitch", _U), ("depth", _U)]


def _ppm(raw, width, height, pitch):
    stride = width * 4
    if width <= 0 or height <= 0 or pitch < stride or len(raw) < pitch * height:
        return None
    if pitch != stride:
        raw = b"".join(raw[y:y+stride] for y in range(0, pitch * height, pitch))
    rgb = bytearray(width * height * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = raw[2::4], raw[1::4], raw[0::4]
    if not any(rgb[::257]) and not any(rgb):
        return None
    return f"P6\n{width} {height}\n255\n".encode("ascii") + rgb


def _iid(value):
    return UUID(value).bytes_le


def _check(hr):
    if hr < 0:
        raise OSError(f"HRESULT 0x{hr & 0xffffffff:08x}")


def _invoke(obj, slot, types=(), args=(), result=ct.c_long):
    # COM ABI, including the three IUnknown slots (six for IInspectable).
    address = ct.cast(obj, ct.POINTER(ct.POINTER(_P)))[0][slot]
    fn = ct.WINFUNCTYPE(result, _P, *types)(address)
    status = fn(obj, *args)
    if result is not None:
        _check(status)


def _close(obj):
    with ExitStack() as cleanup:
        closable = _query(cleanup, obj, "30d5a829-7fa4-4026-83bb-d75bae4ea99e")
        _invoke(closable, 6)


def _own(stack, obj, close=False):
    if not obj.value:
        raise OSError("Interfaccia Windows non disponibile")
    stack.callback(_invoke, obj, 2, result=None)  # Release
    if close:
        stack.callback(_close, obj)
    return obj


def _get(stack, obj, slot, types=(), args=(), close=False):
    out = _P()
    _invoke(obj, slot, (*types, _P), (*args, ct.byref(out)))
    return _own(stack, out, close)


def _query(stack, obj, iid):
    return _get(stack, obj, 0, (_P,), (_iid(iid),))


def _factory(stack, com, name, iid):
    name = "Windows.Graphics.Capture." + name
    string, obj = _P(), _P()
    _check(com.WindowsCreateString(name, len(name), ct.byref(string)))
    try:
        _check(com.RoGetActivationFactory(string, _iid(iid), ct.byref(obj)))
        return _own(stack, obj)
    finally:
        com.WindowsDeleteString(string)


class Capture:
    """One free-threaded frame pool for one visible game window."""
    def __init__(self, stack, hwnd, size, origin=None):
        self.size = size
        com = ct.WinDLL("combase")
        _check(com.RoInitialize(1))
        stack.callback(com.RoUninitialize)
        self.d3d = ct.WinDLL("d3d11")
        device, context, direct = _P(), _P(), _P()
        # Hardware D3D11 device, BGRA support, system feature levels, SDK 7.
        _check(self.d3d.D3D11CreateDevice(None, 1, None, 32, None, 0, 7,
                                         ct.byref(device), None, ct.byref(context)))
        _own(stack, device)
        self.context = _own(stack, context)
        dxgi = _query(stack, device, "54ec77fa-1377-44e6-8c32-88fd5f44c84c")
        _check(self.d3d.CreateDirect3D11DeviceFromDXGIDevice(dxgi, ct.byref(direct)))
        _own(stack, direct)
        interop = _factory(stack, com, "GraphicsCaptureItem", "3628e81b-3cac-4c60-b7f4-23ce0e0c3356")
        item = _get(stack, interop, 3, (_P, _P), (hwnd, _iid("79c3f95b-31f7-4ec2-a464-632ef5d30760")))
        actual = _Size()
        _invoke(item, 7, (_P,), (ct.byref(actual),))
        self.surface = actual.width, actual.height
        self.crop = (0, 0)
        if self.surface != size:
            if origin is None:
                raise OSError("Dimensione della finestra cambiata")
            # WGC uses DWM extended frame bounds (without invisible shadows).
            bounds = (ct.c_long * 4)()
            _check(ct.WinDLL("dwmapi").DwmGetWindowAttribute(_P(hwnd), 9, ct.byref(bounds), ct.sizeof(bounds)))
            x, y = origin[0]-bounds[0], origin[1]-bounds[1]
            if not (0 <= x <= 64 and 0 <= y <= 128 and x+size[0] <= actual.width <= size[0]+128
                    and y+size[1] <= actual.height <= size[1]+192):
                raise OSError("Cornice di BL2 non riconosciuta")
            self.crop = x, y
        factory = _factory(stack, com, "Direct3D11CaptureFramePool", "589b103f-6bbc-5df5-a991-02e28b3b66d5")
        self.pool = _get(stack, factory, 6, (_P, _U, _U, _Size), (direct, _BGRA, 2, actual), close=True)
        session = _get(stack, self.pool, 10, (_P,), (item,), close=True)
        # Optional IGraphicsCaptureSession5 (Windows 11). Request at most 4 Hz.
        try:
            limits = _query(stack, session, "67c0ea62-1f85-5061-925a-239be0ac09cb")
            _invoke(limits, 7, (ct.c_int64,), (2500000,))
        except OSError:
            pass
        # D3D11_TEXTURE2D_DESC: one mip, one sample, staging, CPU read only.
        desc = (_U * 11)(*self.surface, 1, 1, _BGRA, 1, 0, 3, 0, 0x20000, 0)
        self.staging = _get(stack, device, 5, (_P, _P), (desc, None))
        _invoke(session, 6)  # StartCapture

    def read(self):
        with ExitStack() as frame_stack:
            frame = _P()
            _invoke(self.pool, 7, (_P,), (ct.byref(frame),))  # TryGetNextFrame
            if not frame.value:
                return None
            _own(frame_stack, frame, close=True)
            actual = _Size()
            _invoke(frame, 8, (_P,), (ct.byref(actual),))
            if (actual.width, actual.height) != self.surface:
                return None
            surface = _get(frame_stack, frame, 6)
            access = _query(frame_stack, surface, "a9b3d012-3df2-4ee3-b8d1-8695f457d3c1")
            texture = _get(frame_stack, access, 3, (_P,), (_iid("6f15aaf2-d208-4e89-9ab4-489535d34f9c"),))
            _invoke(self.context, 47, (_P, _P), (self.staging, texture), result=None)  # CopyResource
            mapped = _Mapped()
            _invoke(self.context, 14, (_P, _U, _U, _U, _P),
                    (self.staging, 0, 1, 0, ct.byref(mapped)))  # Map for read
            try:
                if not mapped.data or not 4 * actual.width <= mapped.pitch <= 16384:
                    return None
                raw = ct.string_at(mapped.data, mapped.pitch * actual.height)
            finally:
                _invoke(self.context, 15, (_P, _U), (self.staging, 0), result=None)  # Unmap
        x, y = self.crop
        if self.size != self.surface:
            stride = self.size[0]*4
            start = y*mapped.pitch + x*4
            raw = b"".join(raw[n:n+stride] for n in range(start, start+mapped.pitch*self.size[1], mapped.pitch))
            return _ppm(raw, *self.size, stride)
        return _ppm(raw, *self.size, mapped.pitch)
