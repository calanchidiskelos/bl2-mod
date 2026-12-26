"""Recognize the title, verify BL2's character and network mode, then request Continue.

Game-thread only. Event 0 also means Play or Credits in other providers.
No Windows input, character selection or dialog actions.
"""
from hashlib import sha256

from .panel_input import RELEASE


_LIST = "WillowGame.WillowScrollingList:"
_FRONT = "FrontendGFxMovie"
_PROVIDER = "WillowScrollingListDataProviderFrontEnd"
_CONTINUE = 0
_FRIENDS = "Avvio sospeso. Scegli «Solo amici online» o «Pubblica online» in Opzioni di rete → Modalità rete."
_FRIENDS_ONLY = "Solo amici online"
_PUBLIC = "Pubblica online"
_PUBLIC_WAIT = "Attendo che BL2 confermi «Pubblica online»."
_PUBLIC_FAILED = "Avvio sospeso. Verifica «Pubblica online» nelle opzioni di rete di BL2."
_WRONG_SAVE = "Personaggio o partita diversi da quelli scelti per il server."
_WAIT = "Attendo il menu principale con Continua disponibile."
_REOPEN = "Continua non rilevato. Riapri il menu principale di BL2 con un personaggio salvato."
_SAVE = "Seleziona un personaggio già salvato nel menu di BL2."
_ONCE = "Continua già richiesto. Verifica la partita sul server."
_UNAVAILABLE = "Menu di BL2 non riconosciuto. Avvio automatico sospeso."
_TITLE = "WillowGame.WillowGFxMoviePressStart:"
_TITLE_WAIT = "Schermata del titolo. Attendo «Premi qualsiasi tasto»."
_TITLE_SENT = "Titolo riconosciuto. Attendo i controlli di BL2."
_TITLE_MANUAL = "Controlla «Premi qualsiasi tasto» sul server. Se è visibile, premi Invio."
_DIALOGS = ("ConnectingDlg", "ConfirmDisconnectDlg", "ConfirmReturnToTitleDlg",
            "SaveGameDlg", "MatchmakingDialog", "OptionsMovie", "MatchmakingMovie",
            "ServerBrowserMovie", "AccountMovie", "MarketplaceMovie", "NetworkOptionsMovie")


class _Refused(ValueError):
    """Only these messages are safe to display. Never forward SDK exceptions."""


def _require(test, message=_WAIT):
    if not test:
        raise _Refused(message)


def _class_path(desc):
    _require(desc is not None and desc.Class.Name == "PlayerClassDefinition", _SAVE)
    path = desc._path_name()
    _require(type(path) is str and path.startswith("GD_") and len(path) <= 256
             and ".Character.CharClass_" in path and path.isprintable(), _SAVE)
    return path


def _digest(save, slot, play):
    _require(save is not None and save.Class.Name == "PlayerSaveGame"
             and type(slot) is int and 0 <= slot <= 0xffff
             and type(play) is int and 0 <= play <= 2, _SAVE)
    path = _class_path(save.PlayerClassDefinition)
    guid = save.SaveGuid
    words = guid.A, guid.B, guid.C, guid.D
    _require(all(type(v) is int and -(2**31) <= v < 2**32 for v in words)
             and any(words), _SAVE)
    # UE can present GUID components as signed or unsigned 32-bit integers.
    raw = b"".join((word & 0xffffffff).to_bytes(4, "little") for word in words)
    raw += f"\0{slot}\0{play}\0{path}".encode("utf-8")
    return sha256(raw).hexdigest()


def _save(pc):
    _require(pc.HasCachedSaveGame() is True, _SAVE)
    save = pc.GetCachedSaveGame()
    _require(save is not None, _SAVE)
    return save, save.SaveGameId, save.LastPlaythroughNumber


def _loaded_save(pc):
    _require(pc.Class.Name == "WillowPlayerController" and pc.bDeleteMe is False
             and pc.bWaitingForSaveGameId is False and pc.bWaitingForAsyncCharacterLoad is False
             and pc.bLoadingCharacterPackageForClassSwitch is False)
    slot, play = pc.SaveGameFileId, pc.GetCurrentPlaythrough()
    save = getattr(pc, "LastLoadedSaveGame", None)
    # SaveGameId and LastPlaythroughNumber are transient on the loaded
    # object. Only the menu cache, when needed, must agree on those fields.
    if save is None:
        save, cached_slot, cached_play = _save(pc)
        _require(type(cached_slot) is int and cached_slot == slot
                 and type(cached_play) is int and cached_play == play)
    # CharacterClass is the live class read by the host panel. Depending
    # on replication, PlayerClass may still be empty after Continue.
    player = getattr(pc, "PlayerClass", None)
    current = getattr(pc, "CharacterClass", None)
    selected = _class_path(save.PlayerClassDefinition)
    _require(player is not None or current is not None)
    _require(all(_class_path(c) == selected for c in (player, current) if c is not None))
    return save, slot, play


def character(pc):
    """Reconstruct the paired digest in game using the controller's live slot and difficulty."""
    try:
        return _digest(*_loaded_save(pc))
    except Exception:
        return ""


def matches_binding(pc, digest, paired, *, in_game=False):
    """Compare the same save across playthroughs, leaving the selected difficulty intact."""
    try:
        _require(type(digest) is str and type(paired) is str and type(in_game) is bool)
        _require(pc.Class.Name == "WillowPlayerController" and pc.bDeleteMe is False)
        save, slot, play = _loaded_save(pc) if in_game else _save(pc)
        # A stale reading is invalid even when it equals the stored binding.
        _require(digest == _digest(save, slot, play))
        return paired == digest or any(paired == _digest(save, slot, previous)
                                       for previous in range(3) if previous != play)
    except Exception:
        return False


def _key(items):
    movie = items.MyOwnerMovie
    _require(movie is not None and movie.Class.Name == _FRONT and movie.TheList == items)
    key = movie._get_address(), items._get_address()
    _require(all(type(ptr) is int and 0 < ptr < 2**32 for ptr in key))
    return key


def _enum(value, expected):
    # PythonSDK can return an IntEnum. False must not stand in for WNT_Internet.
    return isinstance(value, int) and not isinstance(value, bool) and value == expected


class TitleScreen:
    """Observe the first title only. Never dispatch into a general input handler."""
    def __init__(self):
        self.ready = self.done = False
        self.address = self.since = None

    def bind(self, bind):
        try:
            # BL2 installs the title handler in extBeginWait, after the legal
            # screen. Register the cancellation hooks first.
            self.ready = all(bind(_TITLE+name, callback, required=False, post=post)
                             for name, callback, post in (
                                 ("HandleInputKey_AtTitle", self._manual, False),
                                 ("extContinue", self._leave, False),
                                 ("OnClose", self._leave, False),
                                 ("extBeginWait", self._waiting, True)))
        except Exception:
            self.ready = False

    def _waiting(self, movie, args):
        if self.ready and not self.done:
            address = movie._get_address()
            if type(address) is int and 0 < address < 2**32:
                self.address, self.since = address, None

    def _leave(self, movie, args):
        if self.address == movie._get_address():
            self.done = True

    def _manual(self, movie, args):
        if args.uevent == RELEASE:
            self._leave(movie, args)

    def advance(self, pc, idle, now):
        if self.done or not self.address:
            return ""
        try:
            movie = pc.PressStartMovie
            if (movie is None or movie._get_address() != self.address
                    or pc.Pawn is not None or pc.GetFrontendMovie() is not None):
                self.done = True
                return ""
            if (not idle or pc.Class.Name != "WillowPlayerController"
                    or pc.bDeleteMe is not False or pc.bReturningToMenu is not False
                    or not _enum(pc.WorldInfo.NetMode, 0) or pc.IsPrimaryPlayer() is not True
                    or movie.Class.Name != "WillowGFxMoviePressStart"
                    or str(movie.Name).startswith("Default__") or movie.GetWillowOwner() != pc
                    or movie.bRenderingDisabled is not False or movie.bAsyncInProgress is not False
                    or not _enum(movie.CurrentStartupStep, 0) or movie.IsDialogOpen() is not False
                    or movie.IsAttractPlaying() is not False or pc.IsLoadingMoviePlaying() is not False
                    or not _enum(movie.GetControllerId(0), 0)):
                self.since = None
                return _TITLE_WAIT if idle else "Chiudi F8 per proseguire."
            if self.since is None:
                self.since = now
                return _TITLE_WAIT
            if now - self.since < .5:
                return _TITLE_WAIT
            # This particular movie consumes IE_Released. It runs the normal
            # DLC, sign-in and session checks. Do not fast-forward those steps.
            self.done = True
            movie.HandleInputKey_AtTitle(0, "Enter", RELEASE)
            return _TITLE_SENT
        except Exception:
            self.done = True
            return _TITLE_MANUAL


def _online_mode(movie, settings):
    """Read BL2's selection. Do not silently change who can join a lobby."""
    _require(settings is not None and settings.Class.Name == "WillowOnlineGameSettings"
             and not str(settings.Name).startswith("Default__")
             and _enum(movie.GetNetworkType(settings), 0), _FRIENDS)  # WNT_Internet
    invite = movie.GetInviteType(settings)
    if _enum(invite, 1):  # WIT_FriendsOnly
        return _FRIENDS_ONLY
    _require(_enum(invite, 2), _FRIENDS)  # WIT_Public
    return _PUBLIC


def live_mode(pc):
    """Report the network mode only when all available settings agree."""
    try:
        _require(pc.Class.Name == "WillowPlayerController" and pc.bDeleteMe is False
                 and pc.bReturningToMenu is False)
        world = pc.WorldInfo
        _require(_enum(world.NetMode, 0) or _enum(world.NetMode, 2))
        # GetWPCOwner belongs to the frontend. The HUD inherits GetWillowOwner.
        hud = pc.GetHUDMovie()
        _require(hud is not None and hud.Class.Name == "WillowHUDGFxMovie"
                 and not str(hud.Name).startswith("Default__") and hud.GetWillowOwner() == pc)
        cached = pc.GetOnlineGameSettingsViaDatastore()
        interface = world.Game.GameInterface
        live = interface.GetGameSettings(pc.PlayerReplicationInfo.SessionName) if interface is not None else None
        # A change in progress can leave the HUD and datastore out of sync.
        modes = {_online_mode(hud, settings) for settings in (live, cached)
                 if settings is not None}
        return modes.pop() if len(modes) == 1 else ""
    except Exception:
        return ""


def online_in_game(pc):
    return bool(live_mode(pc))


class Frontend:
    def __init__(self):
        self._bound = self._sent = False
        self._enabled = None
        self._selection = None
        self._public_since = None

    def bind(self, bind):
        """Attach passive observers through Bridge._bind. Fail closed if unavailable."""
        if not self._bound:
            try:
                self._bound = bool(bind(_LIST+"ClearListItems", self._clear, required=False)
                                   and bind(_LIST+"AddListItem", self._add, required=False))
            except Exception:
                self._bound = False
        return self._bound

    def _clear(self, obj, args):
        try:
            if self._enabled and self._enabled[1] == obj._get_address():
                self._enabled = None
        except Exception:
            self._enabled = None

    def _add(self, obj, args):
        try:
            if args.EventID == _CONTINUE and obj.MyOwnerMovie.Class.Name == _FRONT:
                self._enabled = None
                if type(args.EventID) is int and args.bDisabled is False:
                    self._enabled = _key(obj)
        except Exception:
            self._enabled = None

    def _read(self, pc):
        _require(not self._sent, _ONCE)
        _require(self._bound, _UNAVAILABLE)
        _require(pc is not None and pc.Class.Name == "WillowPlayerController")
        net = pc.WorldInfo.NetMode
        _require((_enum(net, 0) or _enum(net, 2))
                 and pc.bDeleteMe is False and pc.bReturningToMenu is False
                 and pc.bWaitingForSaveGameId is False and pc.bWaitingForAsyncCharacterLoad is False
                 and pc.bLoadingCharacterPackageForClassSwitch is False and pc.IsLoadingMoviePlaying() is False)
        movie = pc.GetFrontendMovie()
        _require(movie is not None and movie.Class.Name == _FRONT and movie.GetWPCOwner() == pc)
        _require(movie.bRenderingDisabled is False and movie.IsOverlayMenuOpen() is False
                 and movie.bSplitJoinInProgress is False and movie.bSplitJoinAwaitingNetworkTransition is False
                 and movie.bMatchmakingInProgress is False and pc.GetCharacterSelectMovie() is None
                 and all(getattr(movie, name) is None for name in _DIALOGS),
                 "Chiudi i dialoghi e torna al menu principale di BL2.")
        items = movie.TheList
        _require(items is not None and items.MyOwnerMovie == movie)
        _require(self._enabled == _key(items), _REOPEN)
        provider = items.GetCurrentDataProvider()
        _require(provider is not None and provider.Class.Name == _PROVIDER)
        events = tuple(items.IndexToEventId)
        _require(all(type(v) is int for v in events) and events.count(_CONTINUE) == 1)
        mode = _online_mode(movie, pc.GetOnlineGameSettingsViaDatastore())
        save, slot, play = _save(pc)
        digest = _digest(save, slot, play)
        _require(save.bShowNewPlaythroughNotification is False, "Conferma la difficoltà nel gioco.")
        return digest, save, provider, items, mode

    def inspect(self, pc):
        try:
            digest, save, _, _, mode = self._read(pc)
            self._selection = mode
            return digest, f"{mode}. Salvataggio {save.SaveGameId}, partita {save.LastPlaythroughNumber+1}."
        except _Refused as exc:
            return "", str(exc)
        except Exception:
            return "", _UNAVAILABLE

    def ensure_public(self, pc, digest, now):
        """Explicit host opt-in only. Request once, then wait for BL2's own menu state."""
        try:
            current, _, _, _, mode = self._read(pc)
            _require(type(digest) is str and digest == current, _WRONG_SAVE)
            if mode == _PUBLIC:
                return ""
            _require(mode == _FRIENDS_ONLY, _FRIENDS)
            _require(type(now) in (int, float) and 0 <= now < float("inf"), _PUBLIC_FAILED)
            if self._public_since is None:
                disabled = getattr(pc, "IsPublicModeDisabled", None)
                _require(not callable(disabled) or disabled() is False, _PUBLIC_FAILED)
                _require(pc.CheckCanUpdateInviteType(2, False) is True, _PUBLIC_FAILED)
                # A callback or exception can race the asynchronous SDK request.
                self._public_since = now
                pc.AttemptInternetInviteTypeTransition(2, False)
            _require(0 <= now - self._public_since < 15, _PUBLIC_FAILED)
            return _PUBLIC_WAIT
        except _Refused:
            raise
        except Exception:
            raise ValueError(_PUBLIC_FAILED) from None

    def launch(self, pc, expected_digest):
        try:
            digest, _, provider, items, mode = self._read(pc)
            _require(self._selection is None or self._selection == mode, _FRIENDS)
            _require(type(expected_digest) is str and expected_digest == digest, _WRONG_SAVE)
            # Consume before dispatch: the game can re-enter a hook, or an
            # exception can be raised after BL2 has already acted on Continue.
            self._sent = True
            _require(provider.HandleClick(_CONTINUE, items) is True,
                     "Continua non confermato. Verifica il menu sul server.")
            return "Continua richiesto. Attendo il caricamento della mappa."
        except _Refused:
            raise
        except Exception:
            raise ValueError(_UNAVAILABLE) from None
