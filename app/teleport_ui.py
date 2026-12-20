"""Relative objective diagram. Only the dedicated action requests travel."""
from collections import Counter
from math import hypot

from art import TILE, LINE, TEXT, DIM, QUIET, GOLD, GREEN, icon


_MAP = "#111921"
_GRID = "#1c2a35"
_TABS = {"objective": "Obiettivi", "exit": "Uscite", "fast": "Viaggio rapido",
         "ride": "Catch-A-Ride", "echo": "ECHO"}
_BLOCKED = "#dfa684"


def _position(value):
    return (isinstance(value, tuple) and len(value) == 3
            and all(type(v) in (int, float) and abs(v) <= 3.403e38 for v in value))


def _project(origin, points, width, height):
    """Fit XY in a shared scale, separating near-coincident clickable markers."""
    coords = [(v[0], -v[1]) for v in (origin, *(p.position for p in points))]
    xs, ys = zip(*coords)
    span_x, span_y = max(xs)-min(xs), max(ys)-min(ys)
    scale = min((width-68)/max(1, span_x), (height-86)/max(1, span_y))
    center_x, center_y = min(xs)+span_x/2, min(ys)+span_y/2
    raw = [(width/2+(x-center_x)*scale, height/2-5+(y-center_y)*scale) for x, y in coords]
    px, py = raw[0]
    placed = {}
    # Keep coincident targets in stable positions even if the list reorders.
    for i in sorted(range(len(points)), key=lambda n: points[n].key):
        x, y = raw[i+1]

        def clear(a, b):
            return ((abs(a-px) >= 43 or b <= py-40 or b >= py+56)
                    and all(abs(cx-a) >= 42 or abs(cy-b) >= 42 for cx, cy in placed.values()))

        if not clear(x, y):
            cells = ((a,b) for a in range(24, int(width)-23, 8)
                           for b in range(24, int(height)-23, 8) if clear(a,b))
            x, y = min(cells, key=lambda cell: hypot(cell[0]-x, cell[1]-y))
        placed[i] = (x,y)
    return raw[0], tuple(placed[i] for i in range(len(points)))


def _dashes(canvas, start, end, color, width):
    x, y = start
    dx, dy = end[0]-x, end[1]-y
    length = max(1, hypot(dx, dy))
    for i in range(14, int(length)-18, 11):
        j = min(i+5, length-17)
        canvas.line(((x+dx*i/length, y+dy*i/length), (x+dx*j/length, y+dy*j/length)),
                    color, width)


def _diamond(canvas, x, y, number, selected, allowed, radius):
    def rhombus(r):
        return ((x, y-r), (x+r, y), (x, y+r), (x-r, y))

    color = GOLD if allowed else QUIET
    if selected:
        canvas.poly(rhombus(radius+4), "#705a32" if allowed else "#475264")
    canvas.poly(rhombus(radius), color)
    if not selected:
        canvas.poly(rhombus(radius-2), "#302a20" if allowed else TILE)
    canvas.txt(x, y, str(number), 14 if radius > 14 else 12, "#151920" if selected else color,
               "b", "center")


def _units(distance):
    return f"{distance:,}".replace(",", " ") + " unità"


class TeleportPanel:
    def init_teleport(self):
        self.travel = None
        self.travel_key = None
        self.travel_reading = False
        self.travel_checking = False
        self._travel_requested = True
        self.travel_category = "objective"
        self.travel_page = 0

    def _travel_refresh(self):
        if self.page == 8:
            self._travel_requested = True
            if self.travel_checking:
                # F5 supersedes the pending watch. Disable travel immediately.
                self.travel_checking = False
                self.travel_reading = True

    def _travel_begin(self):
        """Only opening the page or asking for a refresh starts a full scan here."""
        self.travel_reading = self.page == 8 and self._travel_requested
        self.travel_checking = self.page == 8 and not self.travel_reading
        return "watch" if self.travel_checking else self.travel_reading

    def _travel_receive(self, view):
        """Keep the original snapshot and its button callbacks on a quiet poll."""
        checking = self.travel_checking
        self.travel_reading = self.travel_checking = False
        if self.page != 8:
            self.travel = None
            return True
        self._travel_requested = False
        if checking and self.travel == view:
            return False
        self.travel = view
        if not view or not _position(view.origin):
            self.travel_key = None
        return True

    def _travel_selectable(self):
        # A local highlight is safe even while a manual scan is in progress.
        return (self.page == 8 and (not self.busy or self.travel_reading or self.travel_checking)
                and not self.escaping
                and not self.confirming and not self.action_pending and not getattr(self,"closing",False))

    def _travel_idle(self):
        return (getattr(self,"steam",{}).get("role","solo") in ("solo","host")
                and (not self.busy or self.travel_checking) and self._travel_selectable())

    def _travel_groups(self):
        groups = {name: [] for name in _TABS}
        if not self.travel or not _position(self.travel.origin):
            return groups
        counts = Counter(p.key for p in self.travel.points)
        for point in self.travel.points:
            category = getattr(point, "category", "objective")
            if (category in groups and point.key and counts[point.key] == 1
                    and _position(point.position)):
                groups[category].append(point)
        return groups

    def _travel_rows(self):
        return min(6, max(4, (self.h-452)//46))

    def _travel_points(self, groups=None):
        if groups is None:
            groups = self._travel_groups()
        rows = self._travel_rows()
        start = self.travel_page * rows
        return groups[self.travel_category][start:start+rows]

    def _travel_filter(self, category, page=0):
        if not self._travel_selectable():
            return
        points = self._travel_groups().get(category, ())
        if not 0 <= page * self._travel_rows() < len(points):
            return
        self.travel_category, self.travel_page = category, page
        self.travel_key = self.keyboard = None
        self.notice = ""
        self.draw()

    def _travel_tabs(self, left, width, groups, selectable):
        labels = {name: f"{label}  ·  {len(groups[name])}" for name, label in _TABS.items()}
        # Give each label the same padding, including the longer travel station names.
        sizes = {name: round(self.size(label,14,"b")) for name, label in labels.items()}
        padding, extra = divmod(width-8*(len(labels)-1)-sum(sizes.values()),len(labels))
        for i, (name, label) in enumerate(labels.items()):
            tab_width = sizes[name]+padding+(i < extra)
            action = None
            if selectable and groups[name]:
                action = lambda tab=name: self._travel_filter(tab)
            style = "primary" if name == self.travel_category else "soft"
            self.button(left,254,tab_width,label,action,style,h=32)
            left += tab_width+8

    def _travel_select(self, key):
        if not self._travel_selectable() or not any(p.key == key for p in self._travel_points()):
            return
        self.travel_key = key
        self.notice = ""
        self.draw()

    def _travel_submit(self, snapshot, key):
        if (not self._travel_idle() or snapshot is not self.travel
                or not snapshot or not _position(snapshot.origin)):
            return
        if key is None:
            if snapshot.can_return:
                self.request_travel(None)
            return
        point = next((p for p in self._travel_points() if p.key == key), None)
        if point and point.allowed and key == self.travel_key:
            self.request_travel(point)

    def _travel_map(self, x, y, width, height, points, selectable):
        self.box(x, y, width, height, TILE, 12, LINE)
        self.txt(x+15, y+22, "Posizioni relative", 16, TEXT, "b")
        self.txt(x+width-15, y+22, "Schema XY · fuori scala", 12, DIM, "", "e")
        x, y, width, height = x+10, y+44, width-20, height-54
        self.box(x, y, width, height, _MAP, 8)
        for u in range(22, int(width)-10, 32):
            self.line(((x+u,y+1),(x+u,y+height-1)), _GRID)
        for v in range(20, int(height)-10, 32):
            self.line(((x+1,y+v),(x+width-1,y+v)), _GRID)
        for u, v, sx, sy in ((x+9,y+9,1,1), (x+width-9,y+9,-1,1),
                             (x+9,y+height-9,1,-1), (x+width-9,y+height-9,-1,-1)):
            self.line(((u+sx*10,v),(u,v),(u,v+sy*10)), "#536676", 1.5)
        if not self.travel or not _position(self.travel.origin):
            icon(self, "crosshair", x+width/2-15, y+height/2-34, QUIET, 1.35)
            self.txt(x+width/2,y+height/2+20, "Posizione non disponibile", 14, DIM, "b", "center")
            return
        player, markers = _project(self.travel.origin, points, width, height)
        px, py = x+player[0], y+player[1]
        for point, (u,v) in zip(points, markers):
            active = point.key == self.travel_key
            _dashes(self, (px, py), (x+u,y+v), GOLD if active and point.allowed else "#50606e",
                    2 if active else 1)
        self.oval(px-14,py-14,28,28,"#15332f",GREEN,2)
        icon(self, "player", px-9, py-9, GREEN, .82)
        self.box(px-17,py+17,34,18,"#15332f",6)
        self.txt(px,py+26,"TU",12,GREEN,"b","center")
        for n, (point, (u,v)) in enumerate(zip(points, markers), 1):
            if getattr(point,"radius",0):
                ring = GREEN if point.allowed else QUIET
                self.oval(x+u-22,y+v-22,44,44,"",ring,1.5)
            _diamond(self,x+u,y+v,n,point.key == self.travel_key,point.allowed,16)
            if selectable:
                self.hot(x+u-20,y+v-20,40,40,lambda key=point.key:self._travel_select(key))

    def _travel_list(self, x, y, width, height, points, selectable, pages):
        self.box(x,y,width,height,TILE,12,LINE)
        self.txt(x+15,y+22,"Destinazioni",16,TEXT,"b")
        if pages > 1:
            tab, page = self.travel_category, self.travel_page
            previous = (lambda: self._travel_filter(tab,page-1)) if selectable and page else None
            following = (lambda: self._travel_filter(tab,page+1)) if selectable and page+1 < pages else None
            self.button(x+width-141,y+7,34,"‹",previous,"soft",h=28)
            self.txt(x+width-75,y+21,f"{page+1} / {pages}",13,TEXT,"b","center")
            self.button(x+width-43,y+7,34,"›",following,"soft",h=28)
        if not points:
            self.txt(x+18,y+height/2-10,"Nessun punto rilevato",15,TEXT,"b",limit=width-36)
            self.txt(x+18,y+height/2+10,"Entra in una mappa in singolo o da host e premi Aggiorna.",
                     14,DIM,anchor="nw",wrap=width-36)
            return
        step = min(72,(height-48)/len(points))
        for n, point in enumerate(points,1):
            selected = point.key == self.travel_key
            top = y+40+(n-1)*step
            mid = top+step/2
            if selected:
                self.box(x+8,top+1,width-16,step-2,"#3a3122" if point.allowed else "#28303b",
                         8,"#705a32" if point.allowed else "#50596a")
            elif n > 1:
                self.line(((x+16,top),(x+width-16,top)),LINE)
            _diamond(self,x+31,mid,n,selected,point.allowed,13)
            color = GOLD if selected and point.allowed else TEXT if point.allowed else DIM
            self.txt(x+55,mid-8,point.label,14,color,"b",limit=width-75)
            detail = (f"{point.kind}  ·  {_units(point.distance)}" if point.allowed
                      else f"Non disponibile  ·  {point.kind}")
            self.txt(x+55,mid+9,detail,12,DIM if point.allowed else _BLOCKED,limit=width-70)
            if selectable:
                self.hot(x+8,top+1,width-16,step-2,lambda key=point.key:self._travel_select(key))
        if height-40-step*len(points) >= 83:
            bottom = y+height
            self.line(((x+16,bottom-76),(x+width-16,bottom-76)),LINE)
            icon(self,"info",x+17,bottom-52,QUIET,.8)
            self.txt(x+45,bottom-39,"Le linee collegano le posizioni. Il terreno e gli ostacoli non sono visibili.",
                     13,DIM,wrap=width-61)

    def teleport_view(self):
        left, end = 232, self.w-28
        width, height = end-left, self.h-404
        data, groups = self.travel, self._travel_groups()
        idle = self._travel_idle()
        selectable = self._travel_selectable()
        if not groups[self.travel_category] and any(groups.values()):
            self.travel_category = next((name for name in _TABS if groups[name]), "objective")
            self.travel_key, self.travel_page = None, 0
        group, rows = groups[self.travel_category], self._travel_rows()
        pages = max(1, (len(group)+rows-1)//rows)
        index = next((i for i,p in enumerate(group) if p.key == self.travel_key), None)
        if index is None:
            self.travel_key = group[0].key if len(group) == 1 else None
            self.travel_page = min(self.travel_page, pages-1)
        else:
            self.travel_page = index//rows
        points = self._travel_points(groups)
        selected = next((p for p in points if p.key == self.travel_key), None)
        status = data.status if data else "Lettura non riuscita. Premi Aggiorna per riprovare."
        if self.travel_reading:
            status = "Aggiornamento delle destinazioni in corso…"
        elif self.travel_category != "objective":
            zones = [p for p in groups["objective"] if getattr(p,"radius",0) and p.allowed]
            if len(zones)==1:
                status = f"Apri Obiettivi per vedere la zona «{zones[0].label}»."
            elif zones:
                status = f"Apri Obiettivi per vedere le {len(zones)} zone di ricerca."
        self.title("Teletrasporto",status,"Sperimentale")
        if self.w < 950 or self.h < 630:
            self.txt(left,280,"Ingrandisci il pannello per vedere le destinazioni.",15,DIM,limit=width)
            return
        if data and data.can_return:
            back = (lambda: self._travel_submit(data,None)) if idle and _position(data.origin) else None
            self.button(end-322,184,176,"Torna alla partenza",back,"soft","reset")
        self.button(end-136,184,136,"Aggiorna",self.refresh_now if idle else None,"soft","refresh")
        self._travel_tabs(left,width,groups,selectable)
        side = round(width*.41)
        self._travel_map(left,296,width-side-12,height,points,selectable)
        self._travel_list(end-side,296,side,height,points,selectable,pages)
        if selected and not selected.allowed:
            hint = selected.reason or "Destinazione non disponibile."
        elif selected:
            hint = selected.reason or f"{selected.label}  ·  {_units(selected.distance)}"
        else:
            hint = "Scegli un rombo o una destinazione." if points else "In attesa di una destinazione."
        color = TEXT if not selected else GOLD if selected.allowed else _BLOCKED
        self.txt(left,self.h-78,hint,15,color,"b",limit=width-216)
        self.txt(left,self.h-42,"In cooperativa si sposta solo l’host. Potresti incastrarti o attivare eventi per tutto il gruppo.",
                 13,DIM,wrap=width-216)
        submit = None
        if idle and selected and selected.allowed:
            submit = lambda: self._travel_submit(data,selected.key)
        self.button(end-192,self.h-78,192,"Teletrasporto",submit,"primary","flight",h=44)
