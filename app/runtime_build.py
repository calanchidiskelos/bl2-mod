"""Package only BL2 Mod game logic and a local-only session implementation."""
import ast
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import save_backup


_HERE = Path(__file__).absolute().parent
_CORE = frozenset("""
    auto_collect bl2_objects bl2_sdk deathtrap den_scale drop_chance enemy_loot engine
    gear_pools loot_catalog loot_filter lzo1x map_bl2 mission_auto mission_keys mission_loot mission_map
    mission_offer mission_remote mission_unknown mission_use mob_observer mod_config mod_features party_exit
    party_gate party_size save_backup server_link single_quest solo_bl2 standard_ammo standard_money steam_bl2 teleport travel_echo
    travel_floor travel_route travel_stations willow_console
""".split())
_EXCLUDE = {"engine":{"EnginePanel"}, "server_link":{"Control","_close"},
            # Keep read-only package inspection, including in-memory verification of legacy edits.
            "deathtrap":{"apply","_ensure_closed","_keep_original"},
            "steam_bl2":{"_process_id","probe","_roots","_libraries"},
            "solo_bl2":{"_session"}}


class _Internal(ast.NodeTransformer):
    """Keep imports private so our helper names cannot shadow other mods."""
    def visit_ImportFrom(self,node):
        if not node.level and node.module in _CORE:
            node.level = 1
        if not node.level and node.module=="tkinter":
            return None
        return node

    def visit_Import(self,node):
        local = [a for a in node.names if a.name in _CORE]
        external = [a for a in node.names if a.name not in _CORE]
        nodes = [ast.Import(names=external)] if external else []
        if local:
            nodes.append(ast.ImportFrom(module=None,names=local,level=1))
        return nodes


def _source(module,root=_HERE,*,private=True):
    path = (root if module in _CORE else root/"ingame")/(module+".py")
    data = save_backup._read(path,1024*1024)[1]
    tree = ast.parse(data,filename=path.name)
    if module=="map_bl2":
        # Backups only need the Documents location, never log or process discovery.
        tree.body = ast.parse("import os, ctypes\nfrom pathlib import Path").body + [
            node for node in tree.body if getattr(node,"name",None)=="_directory"]
    if module in _EXCLUDE:
        tree.body = [node for node in tree.body if getattr(node,"name",None) not in _EXCLUDE[module]]
    if module=="solo_bl2":
        tree.body += ast.parse("from .local_session import session as _session").body
    elif module=="steam_bl2":
        tree.body += ast.parse("from .local_session import _process_id, probe").body
    code = ast.unparse(_Internal().visit(tree) if private else tree)+"\n"
    compile(code,path.name,"exec")
    return code.encode("utf-8")


def readonly_deathtrap():
    """Installer and updater use absolute imports, with the same exclusions as BL2."""
    return _source("deathtrap",private=False)


def bundle(modules,version,root=_HERE):
    out = BytesIO()
    with ZipFile(out,"w") as archive:
        for module in sorted(_CORE.union(modules,{"local_session","version"})):
            if not module.isidentifier():
                raise ValueError("Nome di modulo non valido.")
            data = (f"VERSION = {version!r}\n".encode() if module=="version"
                    else _source(module,root))
            name = ZipInfo(f"bl2_mod/{module}.py")
            name.compress_type = ZIP_DEFLATED
            name.create_system = 0
            archive.writestr(name,data)
    return out.getvalue()


def portable_bundle(version):
    """Identical gameplay code for the portable SDK and live compatibility driver."""
    return bundle(("__init__","events","objects","roster","driver","diagnostic","runtime","bridge","pacing","session_tools","menu","panel","panel_input","map_target",
                          "system_pointer","fast_travel","container_loot","enemy_drops","gear_rewards","shop_pools","vendors","supply_needs","arena_gather",
                          "coop","lobby","hosting","server_frontend","server_mode","host_scene","minimal_render",
                          "muzzle_guard","dialog_skip",
                          "guest_teleport","revive","voice","rank50","fifth_damage","damage_watch","onslaught"),version)
