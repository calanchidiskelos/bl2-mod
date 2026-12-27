"""Build freestanding BL2 Mod DLLs with portable Zig, without installing it.

Usage: python native/build.py C:/tools/zig.exe C:/out
The default SHA-256 matches the Windows x86_64 executable in Zig 0.15.2.
Official zip SHA-256: 3a0ed1e8799a2f8ce2a6e6290a9ff22e6906f8227865911fb7ddedc3cc14cb0c
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
from struct import unpack_from
import subprocess
from tempfile import TemporaryDirectory


ZIG_SHA256 = "d408dd38eed3e5204af841bcebf70502a4dbbb8399a3a3262be55059370bc018"
TARGETS = {"x64": ("x86_64", 0x8664), "x86": ("i686", 0x14c)}


def verify_pe(path, machine):
    """Reject the wrong architecture, an entry point or any linked runtime."""
    data = path.read_bytes()
    pe, = unpack_from("<I", data, 60)
    arch, _, stamp, _, _, _, flags = unpack_from("<HHIIIHH", data, pe + 4)
    opt = pe + 24
    magic, = unpack_from("<H", data, opt)
    entry, = unpack_from("<I", data, opt + 16)
    directories = opt + (112 if machine == 0x8664 else 96)
    exports, export_size, imports, import_size = unpack_from("<IIII", data, directories)
    if (data[:2] != b"MZ" or data[pe:pe+4] != b"PE\0\0" or arch != machine
            or not flags & 0x2000 or magic != (0x20b if machine == 0x8664 else 0x10b)
            or stamp or entry or not exports or not export_size or imports or import_size):
        raise ValueError(f"Unexpected DLL header or dependencies in {path}")
    return sha256(data).hexdigest()


def build(zig, output, target_name="core"):
    if target_name not in ("core", "driver"):
        raise ValueError("Unknown native target")
    filename = f"bl2_{target_name}.dll"
    output.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().with_name(target_name + ".cpp")
    with TemporaryDirectory(dir=output) as staging:
        env = dict(os.environ, TEMP=staging, TMP=staging, TMPDIR=staging,
                   ZIG_GLOBAL_CACHE_DIR=str(output / "global"),
                   ZIG_LOCAL_CACHE_DIR=str(output / "local"))

        def run(*args):
            subprocess.run([zig, *args], cwd=staging, env=env, check=True)

        for target, (cpu, machine) in TARGETS.items():
            run("clang", "-target", f"{cpu}-pc-windows-msvc", "-std=c++17", "-O2",
                "-ffreestanding", "-fno-exceptions", "-fno-rtti", "-nostdinc", "-nostdlib",
                "-fno-stack-protector", "-c", source, "-o", "core.obj")
            run("lld-link", "/dll", "/noentry", "/nodefaultlib", f"/machine:{target}",
                "/timestamp:0", "/noimplib", f"/out:{filename}", "core.obj")
            dll = Path(staging) / filename
            digest = verify_pe(dll, machine)
            folder = output / target
            folder.mkdir(exist_ok=True)
            dest = dll.replace(folder / dll.name)
            print(digest, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zig", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--target", choices=("core", "driver", "all"), default="all")
    parser.add_argument("--zig-sha256", default=ZIG_SHA256,
                        help="SHA-256 of a separately verified Zig executable")
    args = parser.parse_args()
    zig = args.zig.resolve(strict=True)
    with zig.open("rb") as stream:
        digest = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != args.zig_sha256.lower():
        parser.error("Unexpected SHA-256 for the Zig executable")
    for name in (("core", "driver") if args.target == "all" else (args.target,)):
        build(zig, args.output.resolve(), name)


if __name__ == "__main__":
    main()
