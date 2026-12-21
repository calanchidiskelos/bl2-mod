"""BL2-native dialogs and key events. SDK objects never leave the game thread."""
from html import escape
from time import monotonic

from . import map_target
from .menu import Page
from .version import VERSION


_BOX = "WillowGame.WillowGFxDialogBox:"
_TIP = "<StringAliasMap:GFx_Accept> Seleziona     <StringAliasMap:GFx_Cancel> Indietro     F8 Chiudi"


def _literal(text):
    return escape(str(text),quote=False).replace("\n","<br>")


class Bridge:
    def __init__(self,runtime,menu,sdk,hooks,commands,unreal,log):
        self.runtime,self.menu,self.sdk = runtime,menu,sdk
        self.hooks,self.commands,self.unreal,self.log = hooks,commands,unreal,log
        self.handlers = []
        self.registered = self.stopped = False
        self.dialog = self.pending = self.target = self.destination = None
        self.last_key = self.last_poll = 0.
        self.event = sdk.find_enum("EInputEvent")
        self.seq = 0
        self.errors = set()

    def _bind(self,name,call,*,post=False,required=True):
        phase = self.hooks.Type.POST if post else self.hooks.Type.PRE
        ident = "bl2_mod."+call.__name__
        def guarded(obj,args,ret,func):
            if self.stopped:
                return
            try:
                return call(obj,args)
            except Exception as exc:
                # Never echo typed text, game objects or profile data to the log.
                if name not in self.errors:
                    self.errors.add(name)
                    self.log.error(f"BL2 Mod | {name} | {type(exc).__name__}")
                self._dismiss()
        try:
            if self.hooks.add_hook(name,phase,ident,guarded):
                self.handlers.append((name,phase,ident))
                return True
        except Exception:
            if required:
                raise
        if required:
            raise RuntimeError("Evento non disponibile · "+name)
        self.log.warning("BL2 Mod | evento facoltativo assente | "+name)
        return False

    def start(self):
        self._bind(_BOX+"Accepted",self._accept)
        self._bind(_BOX+"Cancelled",self._cancel)
        self._bind(_BOX+"HandleInputKey",self._box_input)
        self._bind("WillowGame.WillowUIInteraction:InputKey",self._input)
        self._bind("WillowGame.FrontendGFxMovie:SharedHandleInputKey",self._frontend,required=False)
        self._bind("WillowGame.StatusMenuExGFxMovie:HandleMapInputKey",self._map_key,required=False)
        self._bind("Engine.PlayerController:PlayerTick",self._tick,post=True)
        self._bind("Engine.GameViewportClient:PostRender",self._tick,post=True,required=False)
        if not self.commands.has_command("bl2"):
            self.registered = self.commands.add_command("bl2",self._command)

    def shutdown(self):
        if self.stopped:
            return
        self.stopped = True
        self.runtime.close(timeout=1.)
        if self.registered:
            self.commands.remove_command("bl2")
        for hook in reversed(self.handlers):
            self.hooks.remove_hook(*hook)
        self.handlers.clear()

    def _pc(self):
        engine = self.sdk.find_object("WillowGameEngine","Transient.WillowGameEngine_0")
        return engine.GamePlayers[0].Actor

    def _clear(self):
        current,self.dialog = self.dialog,None
        if current:
            dialog = current()
            if dialog is not None:
                dialog.Close()

    def _dismiss(self):
        self.pending = self.target = self.destination = None
        self.menu.close()
        self._clear()

    def _render(self,page):
        self._clear()
        if page is None:
            return
        dialog = self._pc().GFxUIManager.ShowDialog()
        if dialog is None:
            self._dismiss()
            return
        self.dialog = self.unreal.WeakPointer(dialog)
        self.seq += 1
        prefix = f"bl2mod_{self.seq}_"
        dialog.SetText(_literal(page.title),_literal(page.message))
        dialog.SetTooltips(_TIP)
        dialog.SetPriority(254)
        dialog.bNoCancel = False
        for i,label in enumerate(page.buttons):
            # An omitted row would shift CurrentSelection onto a different action.
            if dialog.AppendButton(prefix+str(i),_literal(label),"") is False:
                self._dismiss()
                self.log.warning("BL2 Mod | pulsante non disponibile")
                return
        dialog.SetDefaultButton(prefix+"0",True)
        dialog.ApplyLayout()
        self.log.info(f"BL2 Mod {VERSION} | F8 | finestra {self.seq} | {len(page.buttons)} voci")

    def _notice(self,msg):
        if not msg:
            return
        try:
            pc = self._pc()
            hud = pc.GetHUDMovie()
            if hud is not None:
                hud.AddTrainingText(_literal(msg[:200]),"BL2 Mod",3.5,
                                    self.sdk.make_struct("Color"),"",False,0,
                                    pc.PlayerReplicationInfo,True,0)
        except Exception:
            pass

    def _ours(self,obj):
        return self.dialog is not None and self.dialog()==obj

    def _accept(self,obj,args):
        if self._ours(obj):
            index = obj.CurrentSelection
            self.dialog = None
            self.pending = ("select",index)

    def _cancel(self,obj,args):
        if self._ours(obj):
            self.dialog = None
            self.pending = ("back",None)

    def _toggle(self):
        now = monotonic()
        if now-self.last_key<.25:
            return
        self.last_key = now
        if self.menu.visible or self.dialog or self.pending or self.target:
            self._dismiss()
        else:
            self._render(self.menu.home())

    def _input(self,obj,args):
        if args.Event!=self.event.IE_Pressed:
            return
        if args.Key=="F8":
            self._toggle()
            return self.hooks.Block,True
        if (args.Key=="E" and not self.dialog and not self.pending and not self.target
                and not self.menu.visible and self.menu.state and self.menu.state.exit_key
                and self.menu.state.role=="host"):
            # Never interpret a letter typed into chat or a local menu as travel.
            # The worker separately rechecks the console, role and exit prompt.
            pc = self._pc()
            pri = getattr(pc,"PlayerReplicationInfo",None)
            if getattr(pc,"bIsTyping",True) or getattr(pri,"bGFxMenuOpen",1)!=0:
                return
            self.runtime.request("assist_exit")

    def _frontend(self,obj,args):
        if args.ukey=="F8" and args.uevent==self.event.IE_Pressed:
            self._toggle()
            return self.hooks.Block,True

    def _box_input(self,obj,args):
        if self._ours(obj):
            return self._frontend(obj,args)

    def _command(self,line,length):
        if self.stopped or self.pending or self.dialog or self.menu.visible or self.target:
            return
        if (isinstance(line,str) and line.isascii() and len(line)<=32 and line.isprintable()
                and line.lstrip().lower().startswith("bl2 ")):
            self.pending = ("command",line)

    def _map_message(self,msg):
        self.target = self.destination = None
        self._render(Page("Teletrasporto",msg,("Chiudi",)))

    def _map_key(self,movie,args):
        if (args.ukey!="T" or args.uevent!=self.event.IE_Pressed or self.dialog
                or self.pending or self.target or self.menu.visible
                or getattr(self._pc(),"bIsTyping",True)):
            return
        marker = map_target.capture(movie)
        if marker is None:
            self._map_message("Evidenzia un rombo o una stazione con il riquadro del nome visibile. "
                              "Se il gioco non identifica l’icona usa F8.")
        elif self.runtime.request("travel"):
            self.target = (self.unreal.WeakPointer(movie),marker,monotonic())
        else:
            self._map_message("Attendi la fine dell’operazione in corso.")
        return self.hooks.Block,True

    def _same_icon(self):
        movie,selection,when = self.target
        current = movie()
        return (monotonic()-when<=15 and current is not None
                and map_target.capture(current)==selection)

    def _map_preview(self,reply):
        if not self._same_icon():
            self._dismiss()
            return
        if not reply.ok or reply.travel is None:
            self._map_message(reply.message)
            return
        point = map_target.match(self.target[1],reply.travel)
        if point is None or not point.allowed:
            self._map_message("Nessuna corrispondenza sicura per questa icona. Prova F8 → Teletrasporto.")
            return
        self.destination = point
        self._render(Page("Teletrasporto",f"{point.label} · {point.distance} unità\n"
                          "Sposti solo il tuo personaggio. Potresti saltare una fase della missione.",
                          ("Annulla","Teletrasportami")))

    def _dispatch(self,action,value):
        if self.target:
            point = self.destination
            confirmed = action=="select" and value==1 and point and self._same_icon()
            self._dismiss()
            if confirmed:
                if not self.runtime.request("jump",point):
                    self._map_message("Partita occupata. Ripeti la selezione.")
            return
        if action=="command":
            self._render(self.menu.command(value))
        elif self.menu.visible:
            self._render(self.menu.back() if action=="back" else self.menu.select(value))

    def _tick(self,obj,args):
        # Native UI calls always run here or on another game event. Let BL2
        # finish closing its previous dialog before dispatching its selection.
        now = monotonic()
        if now-self.last_poll<.045:
            return
        self.last_poll = now
        if self.pending:
            operation,self.pending = self.pending,None
            self._dispatch(*operation)
        if self.dialog and self.dialog() is None:
            self._dismiss()
        for reply in self.runtime.drain():
            if self.target and reply.action=="travel" and self.destination is None:
                self._map_preview(reply)
                continue
            page = self.menu.refresh(reply)
            if page is not None:
                self._render(page)
            elif not self.menu.visible and not self.dialog and reply.action not in ("status","tick"):
                self._notice(reply.message)
