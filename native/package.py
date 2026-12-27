"""Assemble the portable Windows x64 console offline. No game or SDK required.

Run from the repository with Python 3.12 or later:
python native/package.py --python ../build-042b/python --licenses ../final-042b/app/licenses.txt
    --native ../native-build --output ../BL2-Indipendente-0.3.0.zip
"""
import argparse
import ast
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
# CPython 3.14.7 desktop files and notices from BL2 Mod Server 0.8.42.
PYTHON_MANIFEST = "4228edf4d0599ce3f5f96a8b9ce9aedb8707b4cd2891d6e03286cf3b9647b122"
LICENSES = "65adedfadf84b89dab6939937daf865323e76647136dfa478d8809ffc5b2622e"
DLLS = {
    "x64": "256b15e504e34249db816147bbddcb97237cd69d1e892402506cea2826249e9d",
    "x86": "ba8239cd4a45b81819d23aee3c28adb4fbaff9e74e73e5d324e6bae1a2329628",
}
CHECK = r"""@echo off
setlocal EnableExtensions DisableDelayedExpansion
"%~dp0python\python.exe" -I -B -S -X utf8 -m independent --check
set "status=%errorlevel%"
pause
exit /b %status%
""".replace("\n", "\r\n").encode("ascii")


def verified(path, digest):
    content = path.read_bytes()
    if sha256(content).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {path}")
    return content


def desktop_python(folder):
    files = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    manifest = "".join(f"{sha256(files[n]).hexdigest()}  {n}\n" for n in sorted(files))
    if sha256(manifest.encode()).hexdigest() != PYTHON_MANIFEST:
        raise ValueError("Expected the unmodified x64 CPython directory from 0.8.42")
    return {"python/" + name: data for name, data in files.items()}


def notices(path):
    # Keep all desktop license texts. The preceding sections cover the game
    # loader, its SDK and embedded 32-bit Python, absent from this package.
    text = verified(path, LICENSES).decode("utf-8")
    return ("BL2 Indipendente\nhttps://github.com/calanchidiskelos/bl2-mod\n\n"
            + text[text.index("CPython 3.14.7"):text.index("GPL-3.0.txt\n\n  ")]
            .replace("per l’installatore", "per la console")
            + text[text.index("openssl.txt\n\n"):]).encode("utf-8")


def modules():
    # Follow deferred imports as well, without importing the app at build time.
    sources = {p.stem: p for p in APP.glob("*.py")}
    pending = {"independent", "independent_session", "engine", "host_snapshot"}
    files = {}
    while pending:
        name = pending.pop()
        path = sources[name]
        if name in files:
            continue
        data = files[name] = path.read_bytes()
        imports = set()
        for node in ast.walk(ast.parse(data, filename=str(path))):
            if isinstance(node, ast.Import):
                imports.update(item.name.split(".")[0] for item in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    raise ValueError(f"Unsupported package import in {path}")
                imports.add(node.module.split(".")[0])
        unexpected = imports - sys.stdlib_module_names - sources.keys()
        if unexpected:
            raise ValueError(f"Non-standalone import in {path}: {sorted(unexpected)}")
        pending.update(imports & sources.keys())
    return {f"app/{name}.py": data for name, data in files.items()}


def gameplay():
    # Use the same builder and allowlist as the server. The launcher and
    # compatibility driver are deliberately absent from the portable SDK.
    sys.path.insert(0, str(APP))
    try:
        from controls import VERSION
        from runtime_build import portable_bundle
        bundle = portable_bundle(VERSION)
    finally:
        sys.path.pop(0)
    with ZipFile(BytesIO(bundle)) as archive:
        for name in archive.namelist():
            source = archive.read(name)
            tree = ast.parse(source, filename=name)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and not node.level:
                    roots = [node.module]
                elif isinstance(node, ast.Import):
                    roots = [alias.name for alias in node.names]
                else:
                    continue
                if any(root.split(".")[0] not in sys.stdlib_module_names for root in roots):
                    raise ValueError(f"Non-portable import in {name}: {roots}")
    return bundle


def driver_hashes():
    tree = ast.parse((APP/"ingame/driver.py").read_bytes())
    hashes, = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
               and len(n.targets) == 1 and getattr(n.targets[0],"id",None) == "HASHES"]
    if set(hashes) != set(DLLS):
        raise ValueError("Missing native driver architecture")
    return hashes


def package(python, licenses, native):
    files = {
        **desktop_python(python),
        **modules(),
        "app/licenses.txt": notices(licenses),
        "native/README.md": (HERE / "README.md").read_bytes(),
        "Analizza.cmd": CHECK,
        "Collegamento.cmd": CHECK.replace(b"--check", b"--native-check"),
        "Gruppo.cmd": CHECK.replace(b"--check", b"--watch"),
        "Funzioni.cmd": CHECK.replace(b"--check", b"--features"),
        "Verifica.cmd": CHECK.replace(b"--check", b"--self-test"),
        "sdk/bl2_mod.zip": gameplay(),
        "sdk/README.md": (HERE / "SDK.md").read_bytes(),
    }
    name = "app/independent.py"
    if files[name].count(b"__GAMEPLAY_SHA__") != 1:
        raise ValueError("Missing gameplay pin")
    files[name] = files[name].replace(b"__GAMEPLAY_SHA__", sha256(files["sdk/bl2_mod.zip"]).hexdigest().encode())
    for arch, digest in DLLS.items():
        files[f"native/{arch}/bl2_core.dll"] = verified(native / arch / "bl2_core.dll", digest)
    for arch, digest in driver_hashes().items():
        files[f"native/{arch}/bl2_driver.dll"] = verified(native / arch / "bl2_driver.dll", digest)
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, data in sorted(files.items()):
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("python", "licenses", "native", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip":
        parser.error("Output must be a .zip file")
    data = package(args.python, args.licenses, args.native)
    args.output.write_bytes(data)
    print(sha256(data).hexdigest(), args.output)


if __name__ == "__main__":
    main()
