"""BL2 Steam 9218157. No injected code or remote commands.

Sblocco and shared gameplay settings require a solo session or a verified
local co-op host. The offline switch retains the strict solo checks.
"""
from contextlib import contextmanager, nullcontext
import ctypes as ct
from ctypes import wintypes as w
from hashlib import sha256
from pathlib import Path
import math
import os
import struct
import threading
import time

from deathtrap import Tuning, State, DEFAULT, PatchError
import steam_bl2

_GAME_HASH = "1231b384aea791bc51286664627d03e27d6a77ffd4ec3bb5001186c136504c17"
_CLASS = "GD_Tulip_DeathTrap.Character.CharClass_DeathTrap"
_ENGINE = "Transient.WillowGameEngine"
_GAIGE = "GD_Tulip_Mechromancer.Character.CharClass_Mechromancer"
CHARACTERS = {
    "GD_Soldier.Character.CharClass_Soldier": "Axton",
    "GD_Siren.Character.CharClass_Siren": "Maya",
    "GD_Mercenary.Character.CharClass_Mercenary": "Salvador",
    "GD_Assassin.Character.CharClass_Assassin": "Zer0",
    _GAIGE: "Gaige",
    "GD_Lilac_PlayerClass.Character.CharClass_LilacPlayerClass": "Krieg",
}
_DT_AI = "GD_Tulip_DeathTrap.AI.WillowAIDef_DeathTrap"
_PREFIX = "GD_Balance_HealthAndDamage.AIParameters.Attribute_"
_lock = threading.RLock()
_indices = {}
_READ = 0x410  # query + read
_CHANGE = 0x28  # operation + write, combined with _READ only after confirmation
_PTR = ct.c_void_p
_ERRORS = (OSError, PatchError, ValueError, OverflowError, struct.error, AttributeError)


class _FloatUnconfirmed(PatchError):
    """The write completed. Recheck ownership before attempting restoration."""


def _require(test, why="Dati di gioco non riconosciuti. Riprova dopo il caricamento."):
    if not test:
        raise PatchError(why)


def _api(fn, parameters, result):
    fn.argtypes, fn.restype = parameters, result
    return fn


def _check_path(exe, expected):
    _require(exe == expected and exe.name.lower() == "borderlands2.exe"
             and exe.parent.name.lower() == "win32" and exe.parent.parent.name.lower() == "binaries",
             "Percorso del gioco non riconosciuto.")
    _require(exe.stat().st_size == 27452248 and sha256(exe.read_bytes()).hexdigest() == _GAME_HASH,
             "Questa versione di Borderlands 2 non è supportata.")


@contextmanager
def _session(folder, change=False, *, serialize=True):
    # A long-lived Noclip handle must not block other mods between checks.
    with _lock if serialize else nullcontext():
        _require(os.name == "nt", "Serve Windows.")
        info = steam_bl2.probe(folder)
        pid = info["pid"]
        _require(pid and info["exe"], "Avvia Borderlands 2 e carica una partita.")
        _require(info["build"] == "9218157", "Build Steam non supportata.")
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        op = _api(kernel.OpenProcess, [w.DWORD,w.BOOL,w.DWORD], w.HANDLE)
        close = _api(kernel.CloseHandle, [w.HANDLE], w.BOOL)
        handle = op(_READ | (_CHANGE if change else 0), False, pid)
        _require(handle, "Windows non ha consentito il collegamento al gioco.")
        try:
            image = _api(kernel.QueryFullProcessImageNameW,
                         [w.HANDLE,w.DWORD,w.LPWSTR,ct.POINTER(w.DWORD)], w.BOOL)
            buf = ct.create_unicode_buffer(32768)
            size = w.DWORD(len(buf))
            _require(image(handle,0,buf,ct.byref(size)))
            _check_path(Path(buf.value), Path(info["exe"]))
            modules = _api(ct.WinDLL("psapi").EnumProcessModulesEx,
                           [w.HANDLE,_PTR,w.DWORD,ct.POINTER(w.DWORD),w.DWORD],w.BOOL)
            base = _PTR()
            _require(modules(handle,ct.byref(base),ct.sizeof(base),ct.byref(size),1))
            _require(base.value and 0x10000 <= base.value < 0x100000000)
            session = _Session(kernel,handle,pid,base.value,change)
            yield session
        finally:
            close(handle)


class _Session:
    def __init__(self,kernel,handle,pid,base,change):
        self.handle,self.pid,self.base = handle,pid,base
        signature = [w.HANDLE,_PTR,_PTR,ct.c_size_t,ct.POINTER(ct.c_size_t)]
        self._get = _api(kernel.ReadProcessMemory,signature,w.BOOL)
        self._put = _api(kernel.WriteProcessMemory,signature,w.BOOL) if change else None
        self._refresh_tables()
        self.engine = self._definition(4542,"WillowGameEngine",_ENGINE)

    def _refresh_tables(self):
        """Reacquire the live UE3 limits before validating newly created objects."""
        # FName and UObject table locations for the single verified 32-bit build.
        names, name_count, name_cap = self._unpack("III",self.base+0x16407F4)
        objects, count, cap = self._unpack("III",self.base+0x1682BD0)
        _require(1000 < name_count <= name_cap <= 1200000 and 6000 < count <= cap <= 1200000)
        self.names, self.name_count = names, name_count
        self.objects, self.count = objects, count
        _require(self._name(self._object(0)) == "Core" and
                 self._name(self._object(2)) == "Object")

    def _read(self,address,size):
        _require(0x10000 <= address < 2**32-size and 0 < size <= 4800000)
        b = ct.create_string_buffer(size)
        n = ct.c_size_t()
        if not self._get(self.handle,address,b,size,ct.byref(n)) or n.value != size:
            raise PatchError("Oggetto non disponibile. Riprova in partita.")
        return b.raw

    def _unpack(self,form,addr):
        return struct.unpack("<"+form,self._read(addr,struct.calcsize("<"+form)))

    def _uint(self,addr):
        return self._unpack("I",addr)[0]

    def _object(self,index):
        _require(0 <= index < self.count)
        return self._uint(self.objects + 4*index)

    def _name(self,obj):
        _require(obj)
        index = self._uint(obj + 0x2C)
        _require(index < self.name_count)
        ptr = self._uint(self.names + 4*index)
        data = self._read(ptr + 16, 96)
        if data[1] == 0:
            return data.decode("utf-16le",errors="replace").partition("\0")[0]
        return data.partition(b"\0")[0].decode("ascii",errors="replace")

    def _class(self,obj):
        return self._name(self._uint(obj + 0x34)) if obj else ""

    def _path(self,obj):
        segments = []
        while obj and len(segments) < 6:
            segments.append(self._name(obj))
            obj = self._uint(obj + 0x28)
        _require(not obj)
        return ".".join(reversed(segments))

    def _definition(self,idx,cls,path):
        cls_obj = self._object(idx)
        _require(self._class(cls_obj) == "Class" and self._name(cls_obj) == cls)
        key = self.pid, self.base, path

        def match(obj, index):
            return (obj >= 0x10000 and self._uint(obj + 0x34) == cls_obj
                    and self._uint(obj + 0x20) == index and self._path(obj) == path)
        cached = _indices.get(key)
        if cached is not None and cached < self.count:
            try:
                obj = self._object(cached)
                if match(obj,cached):
                    return obj
            except PatchError:
                pass
        entries = self._unpack(f"{self.count}I",self.objects)
        for index in range(self.count-1,0,-1):
            obj = entries[index]
            try:
                if match(obj,index) and self._object(index) == obj:
                    _indices[key] = index
                    return obj
            except PatchError:
                continue
        raise PatchError("Attendi il caricamento di Gaige nella squadra." if cls == "AIClassDefinition"
                         else "Attendi il caricamento della partita.")

    def _controlled(self):
        local, count, _ = self._unpack("III",self.engine+0x48C)
        _require(count == 1, "È richiesto un solo giocatore locale.")
        player = self._uint(local)
        _require(self._class(player) == "LocalPlayer")
        pc = self._uint(player + 0x40)
        _require(self._class(pc) == "WillowPlayerController", "Entra in partita.")
        world = self._uint(pc+0xE0)
        _require(self._class(world) == "WorldInfo")
        gri = self._uint(world+0x36C)
        _require(self._class(gri) == "WillowGameReplicationInfo")
        mode = self._read(world+0x370,1)[0]
        n = self._uint(gri+0x1C8)
        _require(mode in (0,2) and n==1, "Disponibile solo in singolo, senza altri giocatori.")
        pawn = self._uint(pc+0x190)
        return pc,pawn,world

    def player(self):
        pc,pawn,world = self._controlled()
        _require(self._class(pawn) == "WillowPlayerPawn" and self._uint(pawn+0xE0) == world,
                 "Attendi che il personaggio sia a piedi in partita.")
        return pc,pawn,world

    def vehicle_driver(self):
        """Read-only identity for previews and observing an already active mod."""
        pc,vehicle,world = self._controlled()
        if self._class(vehicle) not in ("WillowVehicle_WheeledVehicle","WillowVehicle_Tank",
                                       "WillowVehicle_ChopperVehicle","WillowVehicle"):
            return None
        driver = self._uint(vehicle+0x694)
        _require(self._class(driver) == "WillowPlayerPawn" and self._uint(driver+0xE0) == world
                 and self._uint(vehicle+0xE0) == world and self._object(self._uint(driver+0x20)) == driver
                 and not self._uint(driver+0xB8) & 0x10,
                 "Scendi dal veicolo per aggiornare la posizione.")
        return pc,driver,world

    def robot(self):
        pc,pawn,world = authority(self)
        gaige = _gaige_owner(self,(pc,pawn,world))
        dt = self._definition(5156,"AIClassDefinition",_CLASS)
        _require(self._path(self._uint(dt+0x294)) == _DT_AI)
        _require(self._unpack("f",dt+0x2B8)[0] == 360 and self._unpack("f",dt+0x2E0)[0] == 4000)
        values,count,capacity = self._unpack("III",dt+0x160)
        _require(count == 2 and 2 <= capacity <= 8)
        for offset,tail in ((0,"HealthMultiplier"),(20,"EnemyNonWeaponDamageMultiplier")):
            attr,_,ref,init,scale = self._unpack("IfIIf",values+offset)
            _require(self._class(attr) == "AttributeDefinition" and self._path(attr) == _PREFIX+tail)
            _require(not ref and not init and scale == 1.0, "Un’altra mod ha modificato gli attributi.")
        locations = (values+4,values+24,dt+0x40)
        raw = tuple(self._unpack("f",p)[0] for p in locations)
        _require(all(math.isfinite(x) for x in raw))
        tuning = Tuning(round(raw[0]/10),round(raw[1]/4.5),round(raw[2]/120))
        _require(tuning.values() == raw, "Valori inattesi. Nessuna modifica applicata.")
        token = sha256(struct.pack("<8I3f",self.pid,self.base,pc,pawn,world,gaige,dt,values,*raw)).hexdigest()
        definition = self.pid,self.base,dt,values
        _require(authority(self) == (pc,pawn,world) and _gaige_owner(self,(pc,pawn,world)) == gaige,
                 "Squadra cambiata. Riapri il menu con F8.")
        if gaige != pc:
            return State(tuning,"Host · Gaige nel gruppo. Valori per la prossima evocazione.",token,definition), locations
        note = "Gaige collegata. Valori per la prossima evocazione."
        try:
            ability = self._uint(pawn+0xCB8)
            if (ability and self._class(ability) == "DeathtrapActionSkill"
                    and self._uint(ability+0x1B0) == pawn):
                pet = self._uint(ability + 0x234)
                if (pet and self._class(pet) == "WillowAIPawn" and self._uint(pet+0x10C8) == dt
                        and self._uint(pet+0x1108) == pc):
                    speed = self._unpack("f",pet+0x2C0)[0]
                    if 0 < speed < 100000:
                        note = f"Volo sul robot attivo {speed:.0f}. Modifiche dalla prossima evocazione."
        except PatchError:
            pass
        return State(tuning,note,token,definition), locations

    def collision(self):
        player = authority(self)
        identity = _escape_identity(self,*player)
        pawn,cylinder = player[1],identity[-1]
        height,radius = self._unpack("ff",cylinder+0x210)
        _require(18 <= height <= 140 and 0.1 <= radius <= 100)
        _require(not self._uint(player[2]+0x418) and not self._uint(player[2]+0x284)&0x80000
                 and not self._read(pawn+0x7AA,1)[0] and authority(self)==player,
                 "Attendi il caricamento del personaggio a piedi.")
        return identity, radius, self._read(pawn+0x9C,1)[0]

    def _float_change(self,address,old,new):
        _require(self._put is not None and address%4==0)
        _require(self._read(address,4) == struct.pack("<f",old),
                 "Valore cambiato durante la prova. Riapri il menu con F8.")
        n = ct.c_size_t()
        data = struct.pack("<f",new)
        _require(self._put(self.handle,address,data,4,ct.byref(n)) and n.value == 4,
                 "Windows non ha consentito la regolazione.")
        try:
            _require(self._read(address,4)==data)
        except _ERRORS:
            raise _FloatUnconfirmed("Valore non confermato dal gioco.") from None

    def set_robot(self,choice,digest):
        _require(type(choice) is Tuning)
        state,fields = self.robot()
        _require(state.digest == digest,"La sessione è cambiata. Riapri il menu con F8.")
        changes = []
        try:
            for field,old,new in zip(fields,state.tuning.values(),choice.values()):
                if old == new:
                    continue
                _,current = self.robot()
                _require(current == fields)
                changes.append((field,old,new))
                self._float_change(field,old,new)
            result,current = self.robot()
            _require(current == fields and result.tuning == choice)
            return result
        except Exception as exc:
            try:
                for field,old,new in reversed(changes):
                    _,current = self.robot()
                    _require(current == fields)
                    if self._unpack("f",field)[0] == new:
                        self._float_change(field,new,old)
            except Exception:
                raise PatchError("Ripristino non confermato. Riavvia il gioco.") from exc
            raise


_SHARED = "Gioca in singolo o ospita la partita in cooperativa."


def _authority(s, *, driver=False):
    """Keep solo checks intact. Only a verified listen server can add guests."""
    try:
        try:
            read_driver = getattr(s,"vehicle_driver",None) if driver else None
            seated = read_driver() if read_driver else None
            actor = seated if seated is not None else s.player()
        except (PatchError, AttributeError):
            # Local import keeps the low-level session independent of the mod
            # at module initialization. The host path revalidates the roster.
            from party_gate import _host
            return _host(s,allow_driver=True)
        _require(type(actor) is tuple and len(actor) == 3
                 and all(type(ref) is int and 0 < ref < 2**32 for ref in actor),_SHARED)
        return actor,seated is not None,1
    except (*_ERRORS, LookupError, TypeError, RuntimeError) as exc:
        raise PatchError(_SHARED) from exc


def authority(s):
    """Return the local on-foot player in solo or as a verified host."""
    player,driving,_ = _authority(s)
    _require(not driving,"Scendi dal veicolo prima di applicare la modifica.")
    return player


def authority_driver(s):
    """Return the authorized driver, or None for a verified player on foot."""
    player,driving,_ = _authority(s,driver=True)
    return player if driving else None


def party_size(s, player):
    """Count a fresh, authorized roster only for the same local player."""
    current,_,count = _authority(s,driver=True)
    _require(current == player,"Giocatore o partita cambiati.")
    return count


def group_multiplier(base, count, *, fixed=False):
    """Scale from the verified roster. Both scales stop at ×7."""
    _require(type(base) is int and 1 <= base <= 3 and type(count) is int and 1 <= count <= 6,
             "Moltiplicatore o gruppo non valido.")
    return base if fixed or base==1 else min(7,base + count - 1)


def _character_path(s,pc):
    try:
        klass = s._uint(pc+0x35C)
        if (klass and s._class(klass) == "PlayerClassDefinition"
                and s._object(s._uint(klass+0x20)) == klass):
            path = s._path(klass)
            if s._uint(pc+0x35C) == klass:
                return path
    except (*_ERRORS, LookupError, TypeError):
        pass
    return ""


def character(s,pc):
    """Local display label only. A class can never grant host permissions."""
    return CHARACTERS.get(_character_path(s,pc),"")


NO_GAIGE = "Serve Gaige in partita, sul tuo personaggio o nella squadra che ospiti."


def _gaige_owner(s,player):
    """Look up class membership on the host. Never write to another player."""
    pc,_,world = player
    if _character_path(s,pc) == _GAIGE:
        return pc
    count = party_size(s,player)
    if count > 1:
        gri = s._uint(world+0x36C)
        ptr,n,cap = s._unpack("III",gri+0x1C4)
        _require(ptr and n==count and count<=cap<=128)
        for ref in s._unpack(f"{count}I",ptr):
            owner = s._uint(ref+0xA4)
            if not owner or owner == pc:
                continue
            _require(s._class(owner)=="WillowPlayerController" and s._object(s._uint(owner+0x20))==owner
                     and s._uint(owner+0x194)==ref and s._uint(owner+0xE0)==world
                     and not s._uint(owner+0xB8)&0x10)
            klass = s._uint(owner+0x35C)
            if klass and s._class(klass)=="PlayerClassDefinition" and s._path(klass)==_GAIGE:
                _require(s._object(s._uint(klass+0x20))==klass and party_size(s,player)==count
                         and s._uint(owner+0x35C)==klass and s._uint(ref+0xA4)==owner)
                return owner
    raise PatchError(NO_GAIGE)


def inspect(steam, disk, want_robot=True):
    """Return read-only robot and unstick states. Do not retain native handles."""
    if not steam.get("pid"):
        return State(None, "Avvia una partita con Gaige in squadra."), _SHARED, False
    try:
        with _session(steam["folder"]) as s:
            try:
                _,radius,physics = s.collision()
                ready = physics in (1,2) and 20 <= radius <= 70
                position = "A terra" if physics == 1 else "In aria"
                info = (f"{position}  ·  Raggio di collisione {radius:g}" if ready else
                        "È necessario essere a piedi, fuori da un veicolo.")
            except _ERRORS:
                ready = False
                info = ("Ospite · Solo l’host può sbloccare il proprio personaggio."
                        if steam.get("role")=="guest" else "Attendi il caricamento del personaggio a piedi.")
            if not want_robot:
                return State(None,"Apri la mod Deathtrap."),info,ready
            if disk is None or disk.tuning != DEFAULT:
                return State(None,"Per il controllo live serve il file originale di Gaige."),info,ready
            try:
                state = s.robot()[0]
            except PatchError as e:
                state = State(None,str(e))
            return state,info,ready
    except _ERRORS as e:
        msg = str(e) if isinstance(e,PatchError) else "Collegamento non disponibile."
        return State(None,msg),msg,False


def apply_robot(folder,choice,token):
    from deathtrap import inspect_game
    info = steam_bl2.probe(folder)
    _require(inspect_game(info).tuning == DEFAULT,"Per la modalità live ripristina il file originale.")
    with _session(folder,change=True) as session:
        return session.set_robot(choice,token)


def in_foreground(pid):
    user = ct.WinDLL("user32")
    focus = _api(user.GetForegroundWindow, [], w.HWND)()
    owner = w.DWORD()
    fn = _api(user.GetWindowThreadProcessId,[w.HWND,ct.POINTER(w.DWORD)],w.DWORD)
    return bool(focus and fn(focus,ct.byref(owner)) and owner.value == pid)


_CHANGED = "Personaggio cambiato. Se il movimento è anomalo, ricarica la partita."


def _escape_identity(s,pc,pawn,world):
    """Bind the temporary edit to one local pawn, level and owned cylinder."""
    local,n,_ = s._unpack("III",s.engine+0x48C)
    _require(n==1 and local,_CHANGED)
    player,level,cylinder = s._uint(local),s._uint(world+0x420),s._uint(pawn+0x434)
    objects = ((pc,"WillowPlayerController"),(pawn,"WillowPlayerPawn"),(world,"WorldInfo"),
               (player,"LocalPlayer"),(level,"Level"),(cylinder,"CylinderComponent"))
    indices = []
    for obj,kind in objects:
        _require(obj and s._class(obj)==kind,_CHANGED)
        index = s._uint(obj+0x20)
        _require(s._object(index)==obj,_CHANGED)
        indices.append(index)
    pri = s._uint(pc+0x194)
    _require(s._uint(player+0x40)==pc and s._uint(pc+0x66C)==player
             and s._uint(pc+0xE0)==world and s._uint(pawn+0xE0)==world
             and pri and s._uint(pawn+0x1B0)==pc and s._uint(pawn+0x3EC)==pri
             and not (s._uint(pc+0xB8)|s._uint(pawn+0xB8))&0x10
             and s._uint(pawn+0x158)==cylinder and s._uint(cylinder+0x28)==pawn
             and s._uint(pc+0x190)==pawn,_CHANGED)
    return pc,pawn,world,(player,level,pri,*indices),cylinder


def _restore_target(s,identity):
    # A roster change can revoke the right to start a new action. Roll back
    # only our own values, and only on the exact locally controlled objects.
    _require(_escape_identity(s,*identity[:3])==identity,_CHANGED)


def narrow_for_escape(folder, stop, pid):
    """Briefly reduce lateral clearance only. Keep height, floor and physics intact."""
    with _session(folder,change=True) as session:
        _require(session.pid == pid and in_foreground(pid), "Torna alla finestra del gioco.")
        identity, original, physics = session.collision()
        _require(physics in (1,2) and 20<=original<=70,"Devi essere a piedi.")
        cylinder = identity[-1]
        radius = 2.0
        _require(session.collision()==(identity,original,physics),_CHANGED)
        if stop.is_set() or not in_foreground(pid):
            return False
        try:
            session._float_change(cylinder+0x214,original,radius)
            until = time.monotonic()+8
            while not stop.wait(0.10) and time.monotonic()<until:
                current,value,mode = session.collision()
                if current != identity or value!=radius or mode not in (1,2) or not in_foreground(pid):
                    break
        finally:
            _restore_target(session,identity)
            value = session._unpack("f", cylinder+0x214)[0]
            if value == radius:
                session._float_change(cylinder+0x214,radius,original)
            elif value != original:
                raise PatchError("Il gioco ha cambiato il raggio. Ricarica se necessario.")
        return True


def _physics_flag(session,pawn,*,movement,before,after):
    """Only walking/falling <-> flying and the two BL2 collision bits."""
    offset,mask = (0x9C,0xFF) if movement else (0xBF,0x50)
    if movement:
        _require((before,after) in {(1,4),(2,4),(4,2)})
    else:
        _require((before,after) in {(0x50,0),(0,0x50),(0x10,0x50),(0x40,0x50)})
    v = session._read(pawn+offset,1)[0]
    _require((v & mask) == before,"Movimento cambiato durante lo sblocco.")
    data = bytes([(v & ~mask) | after])
    n = ct.c_size_t()
    _require(session._put(session.handle,pawn+offset,data,1,ct.byref(n)) and n.value == 1,
             "Modifica temporanea non riuscita.")
    observed = session._read(pawn+offset,1)[0] & mask
    # A landing may already have changed falling back to walking.
    _require(observed == after or (movement and after == 2 and observed == 1),
             "Il gioco non ha confermato il valore temporaneo.")


def ghost_for_escape(folder, stop, pid, *, on_active=None):
    """Keep local flight until stopped or the controlled pawn is no longer valid."""
    with _session(folder, change=True, serialize=False) as session:
        _require(session.pid == pid and in_foreground(pid), "Torna alla finestra del gioco.")
        identity, radius, mode = session.collision()
        pawn = identity[1]
        _require(mode in (1,2) and 20 <= radius <= 70, "È necessario essere a piedi.")
        _require(session._read(pawn+0xBF,1)[0] & 0x58 == 0x58,
                 "Collisioni già modificate. Prova annullata.")
        _require(session.collision()==(identity,radius,mode),_CHANGED)
        if stop.is_set() or not in_foreground(pid):
            return False
        blocking = False
        try:
            _physics_flag(session,pawn,movement=True,before=mode,after=4)
            _require(session.collision() == (identity,radius,4))
            if stop.is_set() or not in_foreground(pid):
                return False
            blocking = True
            _physics_flag(session,pawn,movement=False,before=0x50,after=0)
            if on_active is not None:
                on_active()
            # Opening F8 or switching windows is how the user gets to Disattiva.
            # Only observe here. Never force the mode back on after a game change.
            while not stop.wait(0.10):
                current,_,physics=session.collision()
                if current!=identity or physics!=4 or session._read(pawn+0xBF,1)[0] & 0x50:
                    break
        finally:
            _restore_target(session,identity)
            # BL2 may already have restored one of the two collision flags.
            masked = session._read(pawn+0xBF,1)[0] & 0x50
            if blocking and masked != 0x50:
                _physics_flag(session,pawn,movement=False,before=masked,after=0x50)
            _require(session._read(pawn+0xBF,1)[0] & 0x50 == 0x50,
                     "Collisioni non confermate. Ricarica la partita.")
            _restore_target(session,identity)
            if session._read(pawn+0x9C,1)[0] == 4:
                # Falling lets the engine find the floor again after leaving a ledge.
                _physics_flag(session,pawn,movement=True,before=4,after=2)
        return True
