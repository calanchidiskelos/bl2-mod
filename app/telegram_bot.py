"""Private Telegram notifications for the Windows server monitor. Worker thread only."""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import http.client
import json
import re
import ssl


_TARGET = "BL2 Mod Server/Telegram"
_GENERIC = 1
_LOCAL_MACHINE = 2
_NOT_FOUND = 1168
_STORAGE = "Non riesco ad accedere al Gestore credenziali di Windows per questo utente."
_INVALID = "Configurazione Telegram non valida. Ripeti l’abbinamento."
_TOKEN = "Verifica il token del bot Telegram."
_RESPONSE = "Risposta di Telegram non verificabile. Controlla la chat."
_NETWORK = "Telegram non raggiungibile. Verifica la connessione."
_CONFLICT = "Il bot usa un webhook o un altro servizio di ricezione. Usa un bot dedicato."
_FORWARDED = {"forward_origin", "forward_from", "forward_date", "forward_from_chat",
              "forward_sender_name", "forward_signature", "forward_from_message_id",
              "sender_chat", "via_bot", "sender_business_bot", "business_connection_id", "edit_date"}


class BotError(Exception):
    """Public Italian messages only. Never include requests, response bodies or OS errors."""


def _token(value):
    if type(value) is not str or not re.fullmatch(r"[1-9][0-9]{0,15}:[A-Za-z0-9_-]{20,128}", value):
        raise BotError(_TOKEN)


def _private_id(value):
    return type(value) is int and 0 < value < 1 << 52


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)
    chat_id: int = field(repr=False)

    def __post_init__(self):
        _token(self.token)
        if not _private_id(self.chat_id):
            raise BotError(_INVALID)


class _Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


def _vault():
    dll = ctypes.WinDLL("advapi32", use_last_error=True)
    pointer = ctypes.POINTER(_Credential)
    for fn, args in (
        (dll.CredWriteW, [pointer, wintypes.DWORD]),
        (dll.CredReadW, [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(pointer)]),
        (dll.CredDeleteW, [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]),
    ):
        fn.argtypes, fn.restype = args, wintypes.BOOL
    dll.CredFree.argtypes, dll.CredFree.restype = [ctypes.c_void_p], None
    return dll


def load() -> Config | None:
    """Retrieve just this user's server bot, without enumerating other credentials."""
    try:
        vault = _vault()
        pointer = ctypes.POINTER(_Credential)()
        if not vault.CredReadW(_TARGET, _GENERIC, 0, ctypes.byref(pointer)):
            if ctypes.get_last_error() == _NOT_FOUND:
                return None
            raise BotError(_STORAGE)
        try:
            cred = pointer.contents
            if (cred.Type != _GENERIC or cred.TargetName != _TARGET or cred.Persist != _LOCAL_MACHINE
                    or not cred.CredentialBlob or not 0 < cred.CredentialBlobSize <= 256):
                raise BotError(_INVALID)
            raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            token, _, ident = raw.decode("ascii").partition("\n")
            if not re.fullmatch(r"[1-9][0-9]{0,15}", ident):
                raise BotError(_INVALID)
            return Config(token, int(ident))
        finally:
            vault.CredFree(pointer)
    except (AttributeError, OSError, ValueError, ctypes.ArgumentError):
        raise BotError(_STORAGE) from None


def save(config: Config) -> None:
    """Keep both values in one generic credential, local to this machine and user."""
    if type(config) is not Config:
        raise BotError(_INVALID)
    raw = f"{config.token}\n{config.chat_id}".encode("ascii")
    blob = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    try:
        cred = _Credential(Type=_GENERIC, TargetName=_TARGET, Persist=_LOCAL_MACHINE,
                           UserName="BL2 Mod Server", CredentialBlobSize=len(raw), CredentialBlob=blob)
        if not _vault().CredWriteW(ctypes.byref(cred), 0):
            raise BotError(_STORAGE)
    except (AttributeError, OSError, ValueError, ctypes.ArgumentError):
        raise BotError(_STORAGE) from None
    finally:
        ctypes.memset(blob, 0, len(raw))


def forget() -> None:
    try:
        if not _vault().CredDeleteW(_TARGET, _GENERIC, 0) and ctypes.get_last_error() != _NOT_FOUND:
            raise BotError(_STORAGE)
    except (AttributeError, OSError, ValueError, ctypes.ArgumentError):
        raise BotError(_STORAGE) from None


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise BotError(_RESPONSE)
    return values


def _error(status):
    if status in (401, 404):
        return _TOKEN
    if status == 409:
        return _CONFLICT
    if status == 403:
        return "Il bot non può scrivere nella chat. Verifica di averlo avviato e sbloccato."
    if status == 429:
        return "Troppe richieste a Telegram. Attendi prima di riprovare."
    return _RESPONSE


def _post(token, method, payload):
    limit = (2 << 20) if method == "getUpdates" else (64 << 10)
    try:
        # A fixed TLS origin, no redirects, retries, proxy or environment key logging.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        conn = http.client.HTTPSConnection("api.telegram.org", timeout=6, context=context)
        try:
            conn.set_debuglevel(0)
            conn.request("POST", f"/bot{token}/{method}",
                         body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                         headers={"Content-Type": "application/json", "Accept": "application/json"})
            reply = conn.getresponse()
            if reply.status != 200:
                raise BotError(_error(reply.status))
            raw = reply.read(limit + 1)
        finally:
            conn.close()
        if len(raw) > limit:
            raise BotError(_RESPONSE)
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if type(doc) is not dict:
            raise BotError(_RESPONSE)
        if doc.get("ok") is not True:
            raise BotError(_error(doc.get("error_code")))
        return doc.get("result")
    except TimeoutError:
        raise BotError("Telegram non ha risposto in tempo. Verifica la chat prima di riprovare.") from None
    except (OSError, http.client.HTTPException):
        raise BotError(_NETWORK) from None
    except (ValueError, RecursionError):
        raise BotError(_RESPONSE) from None


def _chat(message):
    if type(message) is dict:
        chat = message.get("chat")
        if type(chat) is dict and chat.get("type") == "private" and _private_id(chat.get("id")):
            return chat["id"]
    return None


def discover(token: str, code: str) -> Config:
    """Inspect one pending batch. Do not acknowledge updates or change webhook configuration."""
    _token(token)
    if type(code) is not str or not re.fullmatch(r"[a-fA-F0-9]{12}", code):
        raise BotError("Genera un nuovo codice di abbinamento.")
    updates = _post(token, "getUpdates", {"limit": 100, "timeout": 0})
    if type(updates) is not list:
        raise BotError(_RESPONSE)
    if len(updates) >= 100:
        # There may be further matches. Paging by offset would consume messages.
        raise BotError("Troppi messaggi in attesa. Usa un bot dedicato al server.")
    matches = set()
    for update in updates:
        if type(update) is not dict:
            raise BotError(_RESPONSE)
        message = update.get("message")
        chat = _chat(message)
        if (chat is None or message.get("text") != "/start " + code
                or not _FORWARDED.isdisjoint(message) or message.get("is_automatic_forward")):
            continue
        sender = message.get("from")
        if (type(sender) is dict and sender.get("is_bot") is False
                and _private_id(sender.get("id")) and sender["id"] == chat):
            matches.add(chat)
    if not matches:
        raise BotError("Comando non trovato. Invia il comando indicato al bot in chat privata e riprova.")
    if len(matches) != 1:
        raise BotError("Codice usato in più chat. Genera un nuovo codice di abbinamento.")
    return Config(token, matches.pop())


def send(config: Config, text: str) -> None:
    """Send a single plain-text notification and check the returned private chat."""
    if type(config) is not Config:
        raise BotError(_INVALID)
    if type(text) is not str or not 1 <= len(text) <= 4096 or not text.strip() or "\0" in text:
        raise BotError("Testo della notifica Telegram non valido.")
    result = _post(config.token, "sendMessage", {"chat_id": config.chat_id, "text": text,
                                                 "link_preview_options": {"is_disabled": True}})
    if (_chat(result) != config.chat_id or type(result.get("message_id")) is not int
            or result["message_id"] <= 0):
        raise BotError(_RESPONSE)
