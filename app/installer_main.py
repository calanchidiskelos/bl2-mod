"""Desktop entry point for installation and verification only."""
import ctypes
import json
import os
import sys
import tkinter as tk

from art import BG, GOLD, NAV
from controls import VERSION
import game_install
from installer_ui import Installer


def make_window():
    if os.name=="nt":
        try:ctypes.windll.user32.SetProcessDPIAware()
        except OSError:pass
    root=tk.Tk()
    root.title(f"BL2 Mod {VERSION}   •   Borderlands 2")
    root.configure(bg=BG)
    sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
    scale=min(max(1,root.winfo_fpixels("1i")/96), (sw-32)/970,(sh-96)/650)
    scale=max(.7,scale)
    w,h=min(sw-32,round(1120*scale)),min(sh-96,round(798*scale))
    root.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h-50)//2)}")
    root.minsize(round(968*scale),round(650*scale))
    img=tk.PhotoImage(width=32,height=32)
    for y in range(32):
        for x in range(32):
            if abs(x-15.5)<14 and abs(y-15.5)+abs(x-15.5)*.51<16:
                bolt=(5<y<=16 and 21-.95*(y-5)<x<22-.36*(y-5)) or (13<=y<27 and 15-.31*(y-13)<x<24-.91*(y-13))
                img.put(NAV if bolt else GOLD,(x,y))
    root.iconphoto(True,img)
    root.mark=img
    return root,scale


def main():
    args = sys.argv[1:]
    need_vc = "--vc-needed" in args
    if need_vc:
        args.remove("--vc-needed")
    if args == ["--check"]:
        status = game_install.inspect()
        if game_install._HERE.joinpath("runtime").is_dir():
            game_install.loader_files.embedded(game_install._HERE/"runtime")
            status.update(python=sys.version.split()[0],runtime_incluso=True,vc_x86=not need_vc)
        print(json.dumps(dict(programma="BL2 Mod", versione=VERSION, **status),ensure_ascii=False))
        return
    if args:
        raise SystemExit("Avvia senza opzioni o usa --check per la verifica.")
    root,scale = make_window()
    installer = Installer(root,scale,game_install,need_vc=need_vc)
    root.mainloop()
    if installer.request_vc:
        raise SystemExit(73)


if __name__=="__main__":
    main()
