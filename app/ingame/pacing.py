"""Cheap per-host load estimates. Timers never own game objects or delay a frame."""


class Pacing:
    def __init__(self):
        self.level = self._bad = self._good = 0
        self._reset_second()
        self.slots = [None]*4
        self.pause = 0
        self._peaks = []
        self.avoid = 0.
        self._death_until = self._hot_until = self._light_until = 0
        self.loot_level = 0

    def observe_loot(self,now,death,drop_ns,pickup_ns):
        # Two expensive frames after a kill can precede a sustained FPS dip.
        # Ease only optional loot work for a short burst. This signal alone
        # never suppresses team hints or changes enemy grants.
        if death:
            self._death_until = now+2_000_000_000
        if now<self._death_until and (drop_ns>=3_500_000 or pickup_ns>=2_500_000):
            if now<self._hot_until:
                self._light_until = now+1_500_000_000
            self._hot_until = now+750_000_000
        self.loot_level = max(self.level,int(now<self._light_until))

    def schedule(self, peak_ms, at):
        """Avoid stacking cache sweeps on a measured recurring stall."""
        if peak_ms<=33:
            return
        if all(any(abs(at-t-delay)<=1.5 for t in self._peaks) for delay in (60,120)):
            self.avoid = at+60.
        self._peaks = [t for t in self._peaks if at-t<122.] + [at]

    def _reset_second(self):
        self.elapsed = self.frames = self.jank = self.hitches = 0

    def observe(self, gap):
        # Debounce two bad seconds, recover one level at a time. A single
        # expensive render, a high ping or a long worker poll is insufficient.
        self.elapsed += gap
        self.frames += 1
        self.jank += gap > 33_000_000
        self.hitches += gap > 50_000_000
        if self.elapsed < 1_000_000_000:
            return
        fps = self.frames*1e9/self.elapsed
        severity = (2 if fps < 50 or self.hitches >= 3 else
                    1 if fps < 58 or self.jank >= 3 else 0)
        if severity > self.level:
            self._bad += 1
            self._good = 0
            if self._bad >= 2:
                self.level = severity
                self._bad = 0
        elif severity < self.level:
            self._bad = 0
            self._good += 1
            if self._good >= 5:
                self.level -= 1
                self._good = 0
        else:
            self._bad = self._good = 0
        self._reset_second()

    def peers(self, readings, seats=None):
        # Reordering PRIArray must never shuffle a guest or carry over another
        # guest's latency. Addresses stay inside BL2. Zero means no sample.
        active = dict(readings)
        prev = self.slots
        keep = [entry[0] if entry and entry[0] in active else None for entry in prev]
        for key in active:
            if key not in keep and None in keep:
                keep[keep.index(None)] = key
        # Align names of anonymous seats with the faster Monitor heartbeat.
        # Never associate a delta with a different PRI during a move.
        if (type(seats) in (tuple,list) and len(seats)==4
                and [k for k in seats if k] and len([k for k in seats if k])==len(active)
                and {k for k in seats if k}==active.keys()):
            keep = list(seats)
        samples = []
        self.slots = []
        for key, old in zip(keep,prev):
            ping = active.get(key,0)
            before = old[1] if old and old[0]==key else 0
            samples.append([ping,abs(ping-before) if before and ping else None])
            self.slots.append((key,ping) if key is not None else None)
        return samples


class Window:
    """Ten-second histogram in 0.5 ms bins. Never grow with the frame count."""
    def __init__(self):
        self.hist = [0]*3001
        self.over33 = self.over50 = self.deaths = self.pending = 0
        self.sections = {}

    def record(self, gap):
        self.hist[min(3000,int((gap+499999)//500000))] += 1
        self.over33 += gap > 33_000_000
        self.over50 += gap > 50_000_000

    def section(self, name, ns):
        self.sections[name] = max(ns,self.sections.get(name,0))

    def report(self, count, pacing):
        n = 0
        p95 = None
        for index, amount in enumerate(self.hist):
            n += amount
            if p95 is None and n*100 >= count*95:
                p95 = index/2
            if n*100 >= count*99:
                break
        result = dict(p95_ms=p95,p99_ms=index/2,over33=self.over33,over50=self.over50,
                      pressure=pacing.level,pause_ms=round(pacing.pause/1e6,1),
                      deaths=self.deaths,pending_loot=self.pending,
                      sections={k:round(v/1e6,2) for k,v in self.sections.items()})
        pacing.pause = 0
        return result
