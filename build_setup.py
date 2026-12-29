"""Build the portable Windows installer or manual updater with CPython 3.14 x64 and Tk 9."""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

sys.path.insert(0,str(Path(__file__).resolve().parent))
import build_installer
from controls import VERSION
import loader_files


SRC = Path(__file__).resolve().parent/"installer"
PACKAGES = ("collections","compression","ctypes","encodings","importlib","json",
            "pathlib","re","string","sysconfig","tkinter","urllib","zipfile")
NATIVE = ("python.exe","python314.dll","python3.dll","vcruntime140.dll","vcruntime140_1.dll")
DLLS = ("_ctypes.pyd","libffi-8.dll","_tkinter.pyd","tcl90.dll","tcl9tk90.dll",
        "libtommath.dll","zlib1.dll","_queue.pyd","unicodedata.pyd","_zstd.pyd")


def archive(files):
    stream = BytesIO()
    with ZipFile(stream,"w") as out:
        for name,data in sorted(files.items()):
            item = ZipInfo(name)
            item.create_system = 0
            item.compress_type = ZIP_DEFLATED
            out.writestr(item,data)
    return stream.getvalue()


def desktop_python(home, *, tls=False):
    # No site-packages, user startup, cached bytecode, paths or development tools.
    lib = home/"Lib"
    sources = {p.name:p.read_bytes() for p in lib.glob("*.py")
               if p.stem in sys.stdlib_module_names and p.stem!="antigravity"}
    for package in PACKAGES + (("email", "http") if tls else ()):
        for path in (lib/package).rglob("*.py"):
            if not set(path.relative_to(lib).parts) & {"test","tests","__pycache__"}:
                sources[path.relative_to(lib).as_posix()] = path.read_bytes()
    result = {"python/"+name:(home/name).read_bytes() for name in NATIVE}
    result.update({"python/"+name:(home/"DLLs"/name).read_bytes() for name in DLLS})
    if tls:
        for name in ("_socket.pyd", "select.pyd", "_ssl.pyd", "libssl-3.dll", "libcrypto-3.dll"):
            result["python/"+name] = (home/"DLLs"/name).read_bytes()
    result["python/python314.zip"] = archive(sources)
    result["python/python314._pth"] = b"python314.zip\n.\n../app\n"
    return result


def notices(home,*,updater=False,server=False):
    folder = SRC/"notices"
    version = sys.version.split()[0]
    if updater:
        # The updater only carries the desktop runtime.
        sources = ("BL2 Mod • Updater.exe\nhttps://github.com/calanchidiskelos/bl2-mod\n\n"
                   f"CPython {version}\nhttps://github.com/python/cpython/tree/v{version}\n\n"
                   "libffi\nhttps://github.com/libffi/libffi\n\n"
                   "LibTomMath\nhttps://github.com/libtom/libtommath")
        licenses = ()
        if server:
            sources = sources.replace("Updater.exe", "Updater-Server.exe")
            sources += "\n\nOpenSSL\nhttps://github.com/openssl/openssl"
            licenses = ("openssl.txt",)
    else:
        sources = (folder/"Sorgenti.txt").read_text(encoding="utf-8").replace("3.14.7",version)
        licenses = ("GPL-3.0.txt","LGPL-3.0.txt")
        if server:
            sources += "\n\nOpenSSL\nhttps://github.com/openssl/openssl"
            licenses += ("openssl.txt",)
    texts = [("Sorgenti.txt",sources)]
    texts.extend((name,(folder/name).read_text(encoding="utf-8"))
                 for name in (*licenses,"libffi.txt","libtommath.txt"))
    texts.append(("CPython • LICENSE.txt",(home/"LICENSE.txt").read_text(encoding="utf-8")))
    for name,dll in (("tcl","tcl90.dll"),("tk","tcl9tk90.dll")):
        with ZipFile(home/"DLLs"/dll) as z:
            terms = z.read(name+"_library/license.terms")
            texts.append((name+" • license.terms", terms.decode("utf-8")))
    return "\n\n".join(f"{title}\n\n{text}" for title,text in texts).encode("utf-8")


def payload(source=None,*,updater=False,server=False):
    if (sys.platform!="win32" or sys.version_info[:2]!=(3,14)
            or struct.calcsize("P")!=8):
        raise SystemExit("Compila con CPython 3.14 x64 per Windows, inclusi Tcl e Tk 9.")
    home = Path(sys.base_prefix)
    app = build_installer.ROOT/"app"
    if server and updater:
        # Only the updater and its imports. No game runtime, save data or credentials.
        modules = ("server_update", "server_watch", "server_link", "github_release", "lzo1x",
                   "steam_bl2", "save_backup", "map_bl2", "level_files")
        content = {f"app/{m}.py": (app/f"{m}.py").read_bytes() for m in modules}
        content["app/deathtrap.py"] = build_installer.readonly_deathtrap()
        content["app/__main__.py"] = (app/"server_updater_main.py").read_bytes()
    else:
        content = {p:b for p,b in build_installer.files().items() if p.startswith("app/")}
    if updater and not server:
        content["app/__main__.py"] = (app/"updater_main.py").read_bytes()
        for name in ("github_release.py","folder_update.py"):
            content["app/"+name] = (app/name).read_bytes()
    elif not updater:
        # Retain exactly the pinned runtime. Do not copy the SDK archive or third-party mods.
        game = loader_files.payload(source.resolve(strict=True))
        content.update({"app/runtime/"+name:data for name,data in game.items()})
        if server:
            content["app/__main__.py"] = (app/"server_main.py").read_bytes()
            for name in ("server_link.py","server_watch.py","server_alerts.py","telegram_bot.py",
                         "telegram_panel.py","telegram_service.py","server_load.py",
                         "server_performance.py","performance_panel.py","server_background.py",
                         "server_network.py","server_graphics.py","server_handoff.py","server_gpu.py"):
                content["app/"+name] = (app/name).read_bytes()
    content.update(desktop_python(home,tls=server))
    content["app/licenses.txt"] = notices(home,updater=updater,server=server)
    return content


def icon():
    # Match the window icon, including its transparent corners.
    size = 32
    bitmap = bytearray()
    for y in reversed(range(size)):
        for x in range(size):
            shape = abs(x-15.5)<14 and abs(y-15.5)+abs(x-15.5)*.51<16
            bolt = (5<y<=16 and 21-.95*(y-5)<x<22-.36*(y-5)) or (13<=y<27 and 15-.31*(y-13)<x<24-.91*(y-13))
            bitmap.extend((b"\x1c\x17\x14\xff" if bolt else b"\x4c\xc8\xff\xff") if shape else bytes(4))
    body = struct.pack("<IiiHHIIiiII",40,size,2*size,1,32,0,len(bitmap),0,0,0,0)+bitmap+bytes(128)
    return struct.pack("<3H4B2H2I",0,1,1,size,size,0,0,1,32,len(body),22)+body


def build(source,folder,*,updater=False,server=False):
    raw = archive(payload(source,updater=updater,server=server))
    digest = sha256(raw).hexdigest().upper()
    csc = Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    flavor = "Server" if server else "Setup"
    updater_name = "Updater-Server.exe" if server else "Updater.exe"
    out = folder.resolve()/(updater_name if updater else f"BL2-Mod-{flavor}-{VERSION}.exe")
    exe = "Updater.exe" if updater else "Setup.exe"
    options = ["/define:UPDATER"] if updater else [str(SRC/"Redist.cs")]
    if server and updater:
        options.append("/define:SERVER_UPDATER")
    elif server:
        options.extend(("/define:SERVER_MONITOR", str(SRC/"SteamBoot.cs")))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"payload.zip").write_bytes(raw)
        (root/"setup.ico").write_bytes(icon())
        (root/"Build.cs").write_text('internal static class Build { '
            f'public const string Digest="{digest}", Version="{VERSION}";'
            ' }',encoding="ascii")
        subprocess.run([str(csc),"/nologo","/target:winexe","/platform:x64","/optimize+",
                        "/codepage:65001","/langversion:5","/warnaserror+",
                        "/reference:System.IO.Compression.dll","/reference:System.Windows.Forms.dll",
                        "/resource:payload.zip,Payload","/win32icon:setup.ico","/out:"+exe,
                        *options,"Build.cs",str(SRC/"Setup.cs")],cwd=root,check=True)
        data = (root/exe).read_bytes()
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(data)
    print(out, len(data), sha256(data).hexdigest())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--updater",action="store_true",help="Crea Updater.exe per gli aggiornamenti manuali")
    mode.add_argument("--server",action="store_true",help="Crea il monitor portatile per il PC host")
    mode.add_argument("--server-updater",action="store_true",help="Crea Updater-Server.exe per il monitor")
    parser.add_argument("source",type=Path,nargs="?",help="Archivio originale Willow2 3.8 locale per l’installatore")
    parser.add_argument("output",type=Path)
    opt = parser.parse_args()
    if opt.server_updater:
        opt.server = opt.updater = True
    if opt.updater and opt.source is not None:
        parser.error("Con --updater specifica solo la cartella di uscita.")
    if not opt.updater and opt.source is None:
        parser.error("Per l’installatore specifica l’archivio Willow2 3.8 e la cartella di uscita.")
    build(opt.source,opt.output,updater=opt.updater,server=opt.server)
