"""Optional local Windows GPU readings. Never query PDH on the GUI or game thread."""
import ctypes as ct
from threading import Event, Thread
from time import monotonic


_DOUBLE = 0x200  # PDH_FMT_DOUBLE
_MORE = 0x800007D2  # PDH_MORE_DATA


class _Value(ct.Structure):
    _fields_ = [("status",ct.c_uint32),("value",ct.c_double)]


class _Item(ct.Structure):
    _fields_ = [("name",ct.c_wchar_p),("value",_Value)]


def _busiest(items,pid):
    """Different engines can run in parallel. Report the busiest 3D engine."""
    prefix = f"pid_{pid}_"
    return max((round(usage,1) for name,status,usage in items
                if name and name.startswith(prefix) and name.partition("#")[0].endswith("_engtype_3D")
                and status in (0,1) and 0<=usage<=100),default=None)


class _Query:
    def __init__(self):
        pdh = ct.WinDLL("pdh.dll",winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        handle,dword = ct.c_void_p,ct.c_uint32

        def bind(name,*args):
            fn = getattr(pdh,name)
            fn.argtypes,fn.restype = args,dword
            return fn

        self.open = bind("PdhOpenQueryW",ct.c_wchar_p,ct.c_size_t,ct.POINTER(handle))
        self.add = bind("PdhAddEnglishCounterW",handle,ct.c_wchar_p,ct.c_size_t,ct.POINTER(handle))
        self.collect = bind("PdhCollectQueryData",handle)
        self.array = bind("PdhGetFormattedCounterArrayW",handle,dword,ct.POINTER(dword),
                          ct.POINTER(dword),handle)
        self.close = bind("PdhCloseQuery",handle)

    def read(self,counter,pid):
        size,count = ct.c_uint32(),ct.c_uint32()
        if self.array(counter,_DOUBLE,ct.byref(size),ct.byref(count),None)!=_MORE:
            return
        if not 0<size.value<=2**20:
            return
        buf = ct.create_string_buffer(size.value)
        # The list can change between calls. Skip a failed read, never spin.
        if (self.array(counter,_DOUBLE,ct.byref(size),ct.byref(count),buf)
                or count.value*ct.sizeof(_Item)>len(buf)):
            return
        entries = (_Item*count.value).from_buffer(buf)
        return _busiest(((e.name,e.value.status,e.value.value) for e in entries),pid)

    def run(self,pid,stop,publish):
        query,counter = ct.c_void_p(),ct.c_void_p()
        if self.open(None,0,ct.byref(query)):
            return
        try:
            path = r"\GPU Engine(*)\Utilization Percentage"
            if self.add(query,path,0,ct.byref(counter)) or self.collect(query):
                return
            # A rate needs a baseline and a second sample.
            while not stop.wait(1.):
                publish(None if self.collect(query) else self.read(counter,pid))
        finally:
            self.close(query)


class GpuMeter:
    """Each session owns an immutable snapshot. A late result cannot cross sessions."""
    def __init__(self,session):
        self.session = session
        self.stop = Event()
        self.samples = ()
        try:
            Thread(target=self._run,name="BL2 GPU",daemon=True).start()
        except RuntimeError:
            pass

    def _run(self):
        def publish(value):
            self.samples = self.samples[-23:]+((monotonic(),value),)

        try:
            _Query().run(self.session[0],self.stop,publish)
        except Exception:
            pass  # No compatible PDH provider. Keep all other telemetry available.
