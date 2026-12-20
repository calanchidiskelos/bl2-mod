"""Solo/host side mission panel. Drawing the page never sends input."""
from collections import Counter

from art import TILE, LINE, TEXT, DIM, GOLD, GREEN, icon


class MissionPanel:
    quest_mode = "map"
    quest_list = ()
    quest_status = ""
    unknown_list = ()
    unknown_status = ""
    _quest_page = 0
    _quest_selection = None
    _quest_epoch = 0

    def _mission_idle(self):
        return (self.page == 9 and not self.confirming and not self.escaping
                and not self.action_pending and not self.closing)

    def _mission_tab(self, mode):
        if (not self._mission_idle() or self.engine.missions_active
                or mode not in ("map","unknown","dialog") or mode == self.quest_mode):
            return
        self.quest_mode = mode
        self._quest_clear()
        self._quest_page = 0
        self.notice = ""
        self.draw()

    def mission_view(self):
        left, end = 232, self.w-28
        active = self.engine.missions_active
        if active:
            self.quest_mode = "map" if self.engine.single_active else "dialog"
        detail = {
            "map":"Scegli una secondaria e premi Accetta. Il pannello torna al gioco dopo la conferma.",
            "unknown":"Lascia aperto il diario di BL2, torna con F8 e premi Aggiorna.",
            "dialog":"Parla con un personaggio o apri la bacheca. Il pannello non avvia dialoghi.",
        }[self.quest_mode]
        if active and self.quest_mode == "map":
            detail = "Per continuare torna a BL2 con F8. Per annullare premi Interrompi."
        self.title("Missioni secondarie", detail, "Singolo o host")
        tabs = (("map","Dalla mappa"),("unknown","Ignote"),("dialog","In dialogo"))
        step = (end-left+8)/len(tabs)
        for i,(mode,label) in enumerate(tabs):
            callback = None
            if self._mission_idle() and not active:
                callback = lambda tab=mode:self._mission_tab(tab)
            style = "primary" if mode == self.quest_mode else "soft"
            self.button(left+round(i*step),254,round((i+1)*step)-round(i*step)-8,
                        label,callback,style,h=32)
        if self.quest_mode == "map":
            self._mission_map(left,end)
        elif self.quest_mode == "unknown":
            self._mission_unknown(left,end)
        else:
            self._mission_dialog(left,end)

    def _quest_clear(self):
        self._quest_selection = self.keyboard = None
        self._quest_epoch += 1

    def _quest_context(self):
        return self.revision, self.steam.get("pid"), self._quest_epoch

    def _quest_items(self):
        # A duplicated key cannot identify an offer unambiguously.
        counts = Counter(q.key for q in self.quest_list)
        return tuple(q for q in self.quest_list if q.key and counts[q.key] == 1)

    def _quest_rows(self):
        return min(6,max(4,(self.h-460)//46))

    def _quest_ready(self, context, mode="map"):
        return (self._mission_idle() and self.quest_mode == mode and not self.engine.missions_active
                and context == self._quest_context())

    def _quest_change(self, context, page=None, mode="map"):
        if not self._quest_ready(context,mode):
            return
        items = self.unknown_list if mode == "unknown" else self._quest_items()
        if page is None:
            self._quest_clear()
            self.refresh_now()
        elif 0 <= page*self._quest_rows() < len(items):
            self._quest_clear()
            self._quest_page = page
            self.draw()

    def _quest_header(self, left, end, top, status, pages, context, ready, mode):
        page = self._quest_page
        self.txt(left+16,top+22," ".join(status.split()),14,DIM,"b",
                 limit=end-left-(174 if pages>1 else 32))
        if pages > 1:
            previous = (lambda:self._quest_change(context,page-1,mode)) if ready and page else None
            following = (lambda:self._quest_change(context,page+1,mode)) if ready and page+1<pages else None
            self.button(end-141,top+7,34,"‹",previous,"soft",h=28)
            self.txt(end-75,top+21,f"{page+1} / {pages}",13,TEXT,"b","center")
            self.button(end-43,top+7,34,"›",following,"soft",h=28)

    def _unknown_offer(self,entry):
        mission = getattr(entry,"mission",0)
        if not mission or self.steam.get("role","solo") not in ("solo","host"):
            return None
        exact = [q for q in self._quest_items() if getattr(q,"mission",0)==mission
                 and q.title==entry.title]
        return exact[0] if len(exact)==1 else None

    def _accept_unknown(self,context,entry,key):
        if not self._quest_ready(context,"unknown") or not self.steam.get("pid"):
            return
        start = self._quest_page*self._quest_rows()
        if entry not in self.unknown_list[start:start+self._quest_rows()]:
            return
        quest = self._unknown_offer(entry)
        if quest and quest.key==key:
            self._quest_clear()
            self.request_single(quest)
            self.draw()

    def _mission_unknown(self, left, end):
        width, top, bottom = end-left, 296, self.h-110
        context = self._quest_context()
        ready = self._quest_ready(context,"unknown")
        refresh = (lambda:self._quest_change(context,mode="unknown")) if ready else None
        self.button(end-136,184,136,"Aggiorna",refresh,"soft","refresh")
        self.box(left,top,width,bottom-top,TILE,12,LINE)
        items, rows = self.unknown_list,self._quest_rows()
        pages = max(1,(len(items)+rows-1)//rows)
        self._quest_page = min(self._quest_page,pages-1)
        self._quest_header(left,end,top,self.unknown_status or "Missioni ignote nel diario",
                           pages,context,ready,"unknown")
        start = self._quest_page*rows
        visible = items[start:start+rows]
        if not visible:
            self.txt(left+18,(top+bottom)/2,"Nessuna missione ignota rilevata",17,TEXT,"b",limit=width-36)
        else:
            step = min(66,(bottom-top-48)/len(visible))
            for i,quest in enumerate(visible):
                y = top+40+i*step
                if i:
                    self.line(((left+16,y),(end-16,y)),LINE)
                offer = self._unknown_offer(quest)
                space = width-(160 if offer else 36)
                if offer:
                    fn = (lambda entry=quest,key=offer.key:self._accept_unknown(context,entry,key)) if ready else None
                    self.button(end-132,y+step/2-15,116,"Accetta",fn,"soft",h=30)
                self.txt(left+18,y+step/2-9," ".join(quest.title.split()),14,TEXT,"b",limit=space)
                self.txt(left+18,y+step/2+10," ".join(quest.area.split()) or "Zona sconosciuta",
                         13,DIM,limit=space)
        self.txt(left,bottom+24,"Accetta compare solo per le missioni con un’offerta ! verificata in questa zona. "
                 "Dopo la conferma chiudi il diario di BL2 e resta fermo.",
                 14,DIM,anchor="nw",wrap=width)

    def _quest_pick(self, context, key, accept=False):
        if not self._quest_ready(context) or not self.steam.get("pid"):
            return
        # Distances and list order may change between clicks. Resolve the same
        # unique offer in the current session, never a row number or title.
        start = self._quest_page*self._quest_rows()
        page = self._quest_items()[start:start+self._quest_rows()]
        quest = next((q for q in page if q.key == key),None)
        if not quest:
            return
        if accept:
            if self._quest_selection != (context,key):
                return
            self._quest_clear()
            self.request_single(quest)
        else:
            self._quest_selection = context,key
            self.notice = ""
        self.draw()

    def _quest_stop(self):
        if self._mission_idle() and self.quest_mode == "map" and self.engine.single_active:
            self.cancel_single()

    def _mission_map(self, left, end):
        width = end-left
        top, bottom = 296, self.h-136
        active = self.engine.single_active
        context = self._quest_context()
        ready = self._quest_ready(context)
        refresh = (lambda:self._quest_change(context)) if ready else None
        self.button(end-136,184,136,"Aggiorna",refresh,"soft","refresh")
        self.box(left,top,width,bottom-top,TILE,12,LINE)
        if active:
            self._quest_selection = None
            phase = getattr(self.engine.single,"phase","")
            title = {
                "arrive":"Avvicinamento all’offerta",
                "aim":"Orientamento e verifica del punto esclamativo",
                "opening":"Apertura della proposta",
                "dialog":"Verifica dell’offerta",
                "confirm":"Verifica nel diario",
                "return":"Missione accettata · Rientro",
            }.get(phase,"Verifica della missione")
            self.txt(left+18,top+27,title,16,GREEN,"b")
            self.txt(left+18,top+62," ".join(self.missions_offer.split()) or "Missione selezionata",
                     18,TEXT,"b",limit=width-36)
            self.txt(left+18,top+90," ".join(self.missions_note.split()) or "Segui le istruzioni nel gioco.",
                     15,TEXT,anchor="nw",wrap=width-36,limit=(width-36)*3)
            action = self._quest_stop if self._mission_idle() else None
            label = "Interrompi"
            hint = ("Interrompi ferma il rientro. La missione rimane nel diario." if phase=="return" else
                    "La mod segue solo la missione scelta. Puoi interrompere l’operazione in qualsiasi momento.")
        else:
            selected = self._quest_table(left,end,top,bottom,context,ready)
            action = None
            if (selected and ready and self.steam.get("pid")
                    and self.steam.get("role","solo") in ("solo","host")):
                action = lambda:self._quest_pick(context,selected,accept=True)
            label = "Accetta"
            opened = any(q.key==selected and getattr(q,"dialog",False) for q in self._quest_items())
            hint = ("Proposta aperta. Il pannello conferma solo la missione scelta, senza spostarti." if opened else
                    "Chiudi il diario e resta fermo. Il pannello può avvicinarti, orientare la visuale e aprire l’offerta.")
            if self.steam.get("role")=="host":
                hint += " La missione vale per la squadra."
        if self.steam.get("role")=="guest":
            hint = "Solo l’host può gestire le missioni condivise."
        self.txt(left,bottom+15,hint,14,TEXT,anchor="nw",wrap=width-196)
        self.button(end-176,bottom+20,176,label,action,"soft" if active else "primary",h=42)
        self.line(((left,self.h-58),(end,self.h-58)),LINE)
        outcome = self.missions_last or "Nessun comando inviato"
        self.txt(left,self.h-32,"Ultimo esito",13,DIM,"b")
        self.txt(left+100,self.h-32," ".join(outcome.split()),13,TEXT if self.missions_last else DIM,
                 limit=width-100)

    def _quest_table(self, left, end, top, bottom, context, ready):
        width = end-left
        items, rows = self._quest_items(), self._quest_rows()
        pages = max(1,(len(items)+rows-1)//rows)
        index = next((i for i,q in enumerate(items) if self._quest_selection == (context,q.key)),None)
        if index is None:
            self._quest_selection = None
            self._quest_page = min(self._quest_page,pages-1)
        else:
            self._quest_page = index//rows
        page = self._quest_page
        status = self.quest_status or "Missioni nella zona caricata"
        self._quest_header(left,end,top,status,pages,context,ready,"map")
        if not items:
            self.txt(left+18,(top+bottom)/2,"Nessuna missione disponibile",17,TEXT,"b")
            self.txt(left+18,(top+bottom)/2+28,"Entra in una zona in singolo o da host e premi Aggiorna.",
                     14,DIM,limit=width-36)
            return None
        visible = items[page*rows:(page+1)*rows]
        step = min(66,(bottom-top-48)/len(visible))
        for i,quest in enumerate(visible):
            y = top+40+i*step
            mid = y+step/2
            picked = index == page*rows+i
            if picked:
                self.box(left+8,y+1,width-16,step-2,"#3a3122",8,"#705a32")
            elif i:
                self.line(((left+16,y),(end-16,y)),LINE)
            self.oval(left+20,mid-9,18,18,GOLD if picked else TILE,GOLD,1.5)
            self.txt(left+29,mid,"!",12,"#241c0d" if picked else GOLD,"b","center")
            self.txt(left+50,mid-8," ".join(quest.title.split()),14,GOLD if picked else TEXT,"b",
                     limit=width-196)
            source = quest.source+("  ·  Proposta aperta" if getattr(quest,"dialog",False) else
                                   "  ·  Altre proposte disponibili" if quest.more else "")
            self.txt(left+50,mid+9,source,12,DIM,limit=width-196)
            distance = f"{quest.distance:,}".replace(","," ")+" unità"
            self.txt(end-20,mid,distance,13,DIM,"","e",limit=121)
            if ready and self.steam.get("pid"):
                self.hot(left+8,y+1,width-16,step-2,lambda key=quest.key:self._quest_pick(context,key))
        return items[index].key if index is not None else None

    def _missions_ready(self, active, pid):
        if (not self._mission_idle() or self.quest_mode != "dialog" or self.engine.single_active
                or self.engine.missions_active != active):
            return False
        # Stop must remain available during polling, even if BL2 disconnected.
        return active or bool(pid and self.steam.get("pid") == pid
                              and self.steam.get("role","solo") in ("solo","host"))

    def _missions_toggle(self, active, pid):
        if self._missions_ready(active, pid):
            self.request_missions()

    def _mission_dialog(self, left, end):
        width = end-left
        active = self.engine.missions_active
        pid = self.steam.get("pid")
        extra = min(36, max(0, (self.h-650)//4))
        y, height = 296, 74+extra
        mid = y+height/2
        color = GREEN if active else GOLD
        self.box(left, y, width, height, "#192b29" if active else TILE, 12,
                 "#31524a" if active else LINE)
        self.box(left+18, mid-23, 46, 46, "#20443b" if active else "#393022", 10)
        icon(self, "logs", left+28, mid-13, color, 1.18)
        self.txt(left+80, mid-13, "Accetta secondarie", 19, TEXT, "h")
        self.txt(left+80, mid+14, "All’attivazione il pannello crea una copia dell’ultimo salvataggio.",
                 14, DIM, limit=width-232)
        self.txt(end-87, mid, "Attivo" if active else "Spento", 15, GREEN if active else DIM, "b", "e")
        callback = None
        if self._missions_ready(active, pid):
            callback = lambda: self._missions_toggle(active, pid)
        self.switch(end-66, mid, active, callback)

        y += height+10
        row = 42+extra/2
        self.box(left, y, width, row*3, TILE, 12, LINE)
        note = self.missions_note
        if self.action_pending:
            note = "Operazione in corso…"
        elif not note:
            note = ("Avvia BL2 in singolo o da host." if not pid else
                    "In attesa di una proposta." if active else "Lettura disattivata.")
        values = (
            ("Lettura", note, GREEN if active else TEXT),
            ("Ultima proposta", self.missions_offer or "Nessuna proposta rilevata", GOLD if self.missions_offer else DIM),
            ("Ultimo esito", self.missions_last or "Nessun comando inviato", TEXT if self.missions_last else DIM),
        )
        for i, (label, text, ink) in enumerate(values):
            top = y+i*row
            if i:
                self.line(((left+18, top), (end-18, top)), LINE)
            self.txt(left+18, top+row/2, label, 14, DIM, "b")
            space = width-184
            self.txt(left+165, top+row/2, " ".join(text.split()), 14, ink, "b" if i == 1 else "",
                     wrap=space, limit=space*1.72)

        y += 3*row+10
        gap = 44+extra/2
        self.box(left, y+4, 56, 27, "#393022", 6, "#66502d")
        self.txt(left+28, y+17, "Invio", 14, GOLD, "b", "center")
        self.txt(left+70, y+17, "Lascia la proposta aperta con BL2 in primo piano. Il pannello preme Invio "
                 "per accettare in sequenza le secondarie che il gioco propone.",
                 14, TEXT, "b", wrap=width-72)
        icon(self, "shield", left+17, y+gap+6, DIM)
        self.txt(left+70, y+gap+17, "La sequenza si ferma quando si chiude la finestra delle proposte. "
                 "Missioni principali e ricompense restano manuali.",
                 14, DIM, wrap=width-72)
        icon(self, "info", left+17, y+2*gap+6, DIM)
        self.txt(left+70, y+2*gap+17, "La mod resta attiva nelle altre schede. In cooperativa può usarla solo l’host.",
                 14, DIM, wrap=width-72)
