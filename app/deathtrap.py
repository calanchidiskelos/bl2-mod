"""Offline, reversible changes to the three class parameters of Deathtrap only.

For the supported Steam data file the two small LZO ranges can be rewritten
without moving anything else. Each proposed image is decoded and compared
against an independent edit of the uncompressed original before installation.
No game data is shipped with the application.
"""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import stat
from struct import pack, pack_into, unpack_from
import tempfile

import lzo1x
import steam_bl2

FILENAME = "GD_Tulip_Mechro_Streaming_SF.upk"
RELATIVE = Path("DLC", "Tulip", "Compat", "Content", FILENAME)
ORIGINAL = "f635480c2a9e926060703a07e63b18ca0e7c8ecec87a8a245cea5deb7ac46d7d"
FILE_SIZE = 2543381
BLOCK_HASH = "a32a3be0de84cff9eb560f1d973eaeee64c4929cb0992cfd44f4f536e0136886"
BLOCK_RAW, BLOCK_BEGIN, BLOCK_SIZE = 525073, 126994, 15546
# CharClass_DeathTrap: AttributeStartingValues[0:2].BaseValue.BaseValueConstant, AirSpeed.
FIELDS = (639142, 639330, 639882)
LITERALS = (138461, 138496, 138582)
# LZO M3 layout (length, backward distance, literal count). The floats are
# always literals, including when a new value needs a third nonzero byte.
_POWER = ((17,116,4),(27,1505,2),(26,28,1),(18,84,0),(9,433,0),
          (13,769,0),(27,188,1),(60,188,3),(100,188,1),(15,1001,3),
          (9,1157,1),(23,1793,1),(3,124,2),(31,216,0),(17,132,10))
_SPEED = ((16,72,1),(3,184,1),(22,884,7),(6,11,0))


class PatchError(ValueError):
    """A user-readable error that never requests ignoring a failed validation."""


@dataclass(frozen=True)
class Tuning:
    health: int = 1
    damage: int = 1
    speed: int = 10  # tenths of normal flight speed

    def __post_init__(self):
        for value, low, high in ((self.health,1,100),(self.damage,1,100),(self.speed,5,30)):
            if type(value) is not int or not low <= value <= high:
                raise PatchError("Valori di Deathtrap fuori intervallo.")

    def values(self):
        return 10.0*self.health, 4.5*self.damage, 120.0*self.speed

    def label(self):
        speed = f"{self.speed/10:.1f}".replace(".", ",")
        return f"Salute ×{self.health}   ·   Danni ×{self.damage}   ·   Volo ×{speed}"

    def summary(self):
        speed = f"{self.speed/10:.1f}".replace(".", ",")
        return f"salute ×{self.health}, danni base ×{self.damage} e volo ×{speed}"


DEFAULT = Tuning()
SERVER_TUNING = Tuning(health=5, damage=10, speed=13)


@dataclass(frozen=True)
class State:
    tuning: Tuning | None
    detail: str
    digest: str = ""
    # A live definition can survive map changes while the player token expires.
    definition: tuple = ()

    @property
    def compatible(self):
        return self.tuning is not None


def _digest(data):
    return sha256(data).hexdigest()


def _block(data):
    try:
        return lzo1x.decode(data[BLOCK_BEGIN:BLOCK_BEGIN + BLOCK_SIZE], 131072)
    except ValueError as exc:
        raise PatchError("Blocco di Deathtrap non riconosciuto.") from exc


def _original(data):
    if len(data) != FILE_SIZE or _digest(data) != ORIGINAL:
        raise PatchError("Pacchetto differente dalla versione Steam verificata.")
    decoded = _block(data)
    if _digest(decoded) != BLOCK_HASH or _values(decoded) != DEFAULT.values():
        raise PatchError("Valori di partenza non verificabili.")
    return decoded


def _values(block):
    return tuple(unpack_from("<f", block, pos - BLOCK_RAW)[0] for pos in FIELDS)


def _encode_range(block, start, layout, expected):
    pos = start - BLOCK_RAW
    result = bytearray()
    for length, distance, literals in layout:
        if block[pos:pos+length] != block[pos-distance:pos+length-distance]:
            raise PatchError("La struttura del pacchetto è cambiata.")
        if length > 33:
            result.extend((32, length - 33))
        else:
            result.append(30 + length)
        tail = literals if literals < 4 else 0
        result.extend(pack("<H", (distance - 1) * 4 + tail))
        if literals >= 4:
            result.append(literals - 3)
        pos += length
        result.extend(block[pos:pos+literals])
        pos += literals
    if len(result) != expected:
        raise PatchError("Lunghezza dei dati non valida.")
    return result


def build(original, tuning):
    """Create an in-memory proposal from the verified original, never stack a buff."""
    if not isinstance(tuning, Tuning):
        raise PatchError("Impostazioni non valide.")
    block = bytearray(_original(original))
    if tuning == DEFAULT:
        return original
    changed = bytearray(original)
    values = tuning.values()
    for pos, value in zip(FIELDS, values):
        pack_into("<f", block, pos - BLOCK_RAW, value)
    # Use the original two literal bytes when the lower mantissa fits. Otherwise
    # select a fixed-size layout that can represent every integer step exactly.
    for slots, begin, size, pos, layout in (
        ((0,1),138458,78,639126,_POWER),
        ((2,),138568,22,639838,_SPEED),
    ):
        if all(pack("<f", values[i])[:2] == b"\0\0" for i in slots):
            for i in slots:
                offset = LITERALS[i]
                changed[offset:offset+2] = pack("<f", values[i])[2:]
        else:
            changed[begin:begin+size] = _encode_range(block, pos, layout, size)
    if len(changed) != FILE_SIZE or _block(changed) != block:
        raise PatchError("Verifica del pacchetto fallita. Nessun file modificato.")
    return bytes(changed)


def _backup():
    base = os.environ.get("LOCALAPPDATA")
    if not base or not Path(base).is_absolute() or base.startswith("\\\\"):
        raise PatchError("Cartella locale dei backup non disponibile.")
    return Path(base) / "BL2 Mod" / "Backup" / ORIGINAL[:16] / (FILENAME + ".bak")


def _safe_file(path):
    meta = path.lstat()
    if (not stat.S_ISREG(meta.st_mode) or meta.st_size != FILE_SIZE
            or getattr(meta, "st_file_attributes", 0) & 0x400):
        raise PatchError("File di Deathtrap assente, collegato o di versione diversa.")
    return path.read_bytes()


def _target(folder):
    root = Path(folder)
    if (not root.is_absolute() or str(root).startswith("\\\\")
            or not (root/"Binaries"/"Win32"/"Borderlands2.exe").is_file()):
        raise PatchError("Seleziona l’installazione locale di Borderlands 2.")
    target = root / RELATIVE
    if target.resolve() != root.resolve() / RELATIVE:
        raise PatchError("Il pacchetto rinvia a un’altra cartella.")
    return target


def _identify(current):
    digest = _digest(current)
    if digest == ORIGINAL:
        _original(current)
        return State(DEFAULT, "File originale verificato", digest), current
    backup = _backup()
    if not backup.is_file():
        raise PatchError("File non riconosciuto. Nessuna modifica consentita.")
    original = _safe_file(backup)
    _original(original)
    try:
        hp, damage, speed = _values(_block(current))
        tuning = Tuning(round(hp / 10), round(damage / 4.5), round(speed / 120))
    except (ValueError, OverflowError) as exc:
        raise PatchError("File diverso da quello creato da BL2 Mod.") from exc
    if build(original, tuning) != current:
        raise PatchError("Rilevate modifiche esterne. File lasciato intatto.")
    return State(tuning, "Mod applicata al file", digest), original


def inspect_game(steam):
    """Read-only preflight. A loaded game may still have the previous values."""
    if steam.get("status") not in {"installed","running"} or not steam.get("folder"):
        return State(None, "Installa il gioco e attendi la fine degli aggiornamenti.")
    try:
        target = _target(steam["folder"])
        return _identify(_safe_file(target))[0]
    except PatchError as exc:
        return State(None, str(exc))
    except OSError:
        return State(None, "Pacchetto di Gaige non trovato o non leggibile.")


def _ensure_closed(folder):
    if steam_bl2._process_id(strict=True) is not None:
        raise PatchError("Chiudi Borderlands 2 prima di modificare il file.")
    info = steam_bl2.probe(folder)
    if info["status"] != "installed" or info["pid"] is not None:
        raise PatchError("Gioco in esecuzione o aggiornamento Steam in corso.")


def _keep_original(data):
    _original(data)
    backup = _backup()
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        # Write and check before publication. On Windows rename never replaces
        # an existing destination, including when two panels race.
        fd, scratch = tempfile.mkstemp(dir=backup.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            _original(_safe_file(Path(scratch)))
            os.rename(scratch, backup)
        finally:
            Path(scratch).unlink(missing_ok=True)
    if _safe_file(backup) != data:
        raise PatchError("Backup già presente ma diverso. Operazione annullata.")


def apply(folder, tuning, expected_digest):
    """Called only by an explicit confirmation, with the game shut down."""
    _ensure_closed(folder)
    target = _target(folder)
    current = _safe_file(target)
    state, original = _identify(current)
    if state.digest != expected_digest:
        raise PatchError("Il file è cambiato. Aggiorna il pannello e riprova.")
    if state.tuning == tuning:
        return state
    proposal = build(original, tuning)
    _keep_original(original)
    fd, scratch = tempfile.mkstemp(dir=target.parent, prefix=".bl2mod-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(proposal)
            stream.flush()
            os.fsync(stream.fileno())
        if _safe_file(Path(scratch)) != proposal:
            raise PatchError("Copia temporanea non verificata.")
        _ensure_closed(folder)
        if _safe_file(_target(folder)) != current:
            raise PatchError("File cambiato durante la preparazione. Operazione annullata.")
        os.replace(scratch, target)
    finally:
        Path(scratch).unlink(missing_ok=True)
    if _safe_file(target) != proposal:
        raise PatchError("Verifica finale fallita. Il backup originale è disponibile.")
    return State(tuning, "File originale verificato" if tuning == DEFAULT else
                 "Mod applicata al file", _digest(proposal))
