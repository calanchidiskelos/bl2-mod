"""Build the desktop installer with the project's Python code only."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).absolute().parent
sys.path.insert(0,str(ROOT/"app"))
import game_install
from runtime_build import readonly_deathtrap
from controls import VERSION

_MODULES = """art surface console_config console_hints steam_bl2 game_install
              installer_ui save_backup map_bl2 level_files loader_files panel_install
              lzo1x legacy_files""".split()


def files():
    own = game_install._own()
    files = {f"app/{m}.py":(ROOT/"app"/(m+".py")).read_bytes() for m in _MODULES}
    files["app/deathtrap.py"] = readonly_deathtrap()
    files.update({name:(ROOT/name).read_bytes() for name in ("Avvia BL2 Mod.cmd","README.md")})
    files["app/controls.py"] = f'VERSION = "{VERSION}"\n'.encode("ascii")
    files["app/__main__.py"] = (ROOT/"app"/"installer_main.py").read_bytes()
    files["app/bl2_mod.zip"] = own[game_install._BUNDLE]
    files["app/bootstrap.py"] = own[game_install._START]
    return files


def build(path):
    sources = files()
    with ZipFile(path,"w") as archive:
        for name,data in sorted(sources.items()):
            info = ZipInfo("BL2 Mod/"+name)
            info.create_system = 0
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info,data)
    with ZipFile(path) as archive:
        for name,data in sources.items():
            assert archive.read("BL2 Mod/"+name)==data
    print(path,sha256(path.read_bytes()).hexdigest())


if __name__=="__main__":
    target = Path(sys.argv[1]) if len(sys.argv)==2 else Path.cwd()
    build(target/f"BL2-Mod-{VERSION}.zip")
