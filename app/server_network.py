"""Monitor-side session management. No sockets, credentials or game memory."""
from collections import deque
import os
import time

import save_backup
import server_link


_HEADER = b"BL2 Mod Server - sessioni 1\n"


def _size(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return 0
    save_backup._safe(info,False)
    with path.open("rb") as stream:
        if stream.read(len(_HEADER))!=_HEADER:
            raise ValueError("Registro delle sessioni non riconosciuto.")
    return info.st_size


def _append(text):
    path = server_link._root()/"sessioni.log"
    size = _size(path)
    data = (time.strftime("%d/%m/%Y ")+text+"\n").encode("utf-8")
    if size+len(data)>256*1024:
        old = path.with_name("sessioni.precedenti.log")
        _size(old)
        os.replace(path,old)
        size = 0
    with path.open("ab" if size else "xb") as f:
        f.write(data if size else _HEADER+data)


class _Peer:
    def __init__(self,tag,stamp):
        self.tag,self.since = tag,stamp
        self.values = deque(maxlen=60)
        self.now = self.delta = None
        self.pending = None

    def sample(self,stamp,ping):
        self.pending = None
        while self.values and stamp-self.values[0][0]>180:
            self.values.popleft()
        prev = self.now
        self.now = ping or None
        self.delta = abs(ping-prev) if ping and prev else None
        if ping:
            self.values.append((stamp,ping,self.delta))

    def report(self,stamp):
        values = sorted(p for _,p,_ in self.values)
        n = len(values)
        median = (values[n//2]+values[(n-1)//2]+1)//2 if n else None
        p95 = values[(95*n-1)//100] if n else None
        recent = list(self.values)[-5:]
        if not self.now:
            quality = "Senza dato"
        elif n<3:
            quality = "In misura"
        elif sum(p>=150 for _,p,_ in recent)>=3:
            quality = "Ping alto"
        elif sum((d or 0)>=40 for _,_,d in recent)>=2:
            quality = "Variabile"
        else:
            quality = "Regolare"
        return dict(occupied=True,now=self.now,median=median,p95=p95,delta=self.delta,
                    samples=n,quality=quality,seconds=max(0,int(stamp-self.since)))


class Network:
    """Use only fresh paired heartbeats. Travel, crashes and gaps are not logouts."""
    def __init__(self):
        self.events = deque(maxlen=5)
        self.pid = self.last = self.map = self.refreshed = None
        self.peers = [None]*4
        self.valid = self.problem = self.gap = self.recovering = self.error = False
        self.invalid_at = None
        self.mode = ""

    def _event(self,message):
        text = time.strftime("%H:%M:%S · ")+message
        self.events.appendleft(text)
        try:
            _append(text)
            self.error = False
        except (OSError,ValueError):
            self.error = True

    def crash(self,code):
        if self.pid is None or type(code) is not int or not 0<=code<=0xffffffff:
            return
        count = sum(p is not None for p in self.peers)
        self._event(f"Arresto host 0x{code:08X} · ospiti all’ultima lettura {count}")
        self.recovering = True

    def _start(self,pid):
        if self.pid and not self.recovering:
            self._event("Fine monitoraggio della partita")
        if pid:
            self._event("Riavvio dopo arresto host" if self.recovering else "Avvio host")
        saved = self.events,self.recovering,self.error
        self.__init__()
        self.events,self.recovering,self.error = saved
        self.pid = pid

    def _close(self,index,peer):
        last = peer.now
        quality = peer.report(self.last)["quality"]
        reason = ("ping alto recente" if quality=="Ping alto" else
                  "ping variabile recente" if quality=="Variabile" else
                  f"ultimo ping {last} ms" if last else "ping assente")
        self._event(f"Posto {index+1} libero · {reason} · causa non confermata")
        self.peers[index] = None

    def _roster(self,stamp,packet,mode):
        zone,valid,refreshed = packet[:3]
        transition = zone!=self.map or self.gap or self.last is None or stamp-self.last>10
        if transition:
            if self.map is not None:
                self._event("Cambio mappa · nuova lettura dei posti" if zone!=self.map else
                            "Ripresa dei dati · nuova lettura dei posti")
            elif self.recovering:
                self._event("Sessione ripristinata dopo l’arresto")
            else:
                self._event("Sessione host rilevata")
            self.peers = [None]*4
            self.invalid_at,self.problem = None,False
            self.map,self.gap,self.recovering = zone,False,False
        if self.refreshed is not None and refreshed>self.refreshed:
            self._event("Richiesto a BL2 l’aggiornamento dei posti liberi")
        self.refreshed = refreshed
        if mode and self.mode and self.mode!=mode:
            self._event("Modalità della lobby cambiata")
        self.mode = mode
        self.valid = bool(valid)
        if not valid:
            if self.invalid_at is None:
                self.invalid_at = stamp
            elif not self.problem and stamp-self.invalid_at>=8:
                self._event("Verificare i cinque posti e la squadra dell’host")
                self.problem = True
        else:
            if self.problem:
                self._event("Posti e squadre ripristinati")
            self.invalid_at,self.problem = None,False
        for i,(tag,ping) in enumerate(zip(packet[3::2],packet[4::2])):
            peer = self.peers[i]
            if peer and peer.tag!=tag:
                if peer.pending is None:
                    peer.pending = stamp
                    peer.now = peer.delta = None
                if not tag and stamp-peer.pending<2:
                    continue
                self._close(i,peer)
                peer = None
            if tag:
                if peer is None:
                    peer = self.peers[i] = _Peer(tag,stamp)
                    action = "occupato" if transition else "ingresso"
                    self._event(f"Posto {i+1} · {action}")
                peer.sample(stamp,ping)
        self.last = stamp

    def poll(self,pid,presence,mode):
        now = time.monotonic()
        if pid!=self.pid:
            self._start(pid)
        mode = mode if mode in ("Pubblica online","Solo amici online") else ""
        fresh = False
        if pid and presence and mode:
            stamp,packet = presence
            if (type(stamp) in (int,float) and 0<=now-stamp<=7 and server_link.seats(packet)
                    and (self.last is None or stamp>=self.last)):
                fresh = True
                if stamp!=self.last:
                    self._roster(stamp,packet,mode)
        if self.last is not None and now-self.last>10 and not self.gap:
            self.gap = True
            self._event("Dati sospesi · attendo conferma della sessione")
        if not fresh or self.gap:
            label = ("Dati in attesa" if pid else "Sessione sospesa" if self.recovering else "Monitor fermo")
            detail = "Serve una lettura recente della lobby online."
            rows = [dict(occupied=None)]*4
        else:
            rows = [dict(occupied=False) if p is None else dict(occupied=None) if p.pending is not None
                    else p.report(self.last) for p in self.peers]
            count = sum(row["occupied"] is True for row in rows)
            uncertain = any(row["occupied"] is None for row in rows)
            if uncertain:
                label = "Verifica uscita"
            elif not self.valid:
                label = "Verifica squadre"
            else:
                label = "Lobby completa" if count==4 else "Lobby attiva"
            seats = "posti da verificare" if uncertain or not self.valid else f"{count+1}/5 posti · host separato"
            detail = self.mode+" · "+seats
        if self.error:
            detail += " · registro non disponibile"
        return dict(label=label,detail=detail,peers=rows,events=tuple(self.events))
