"""Read one BL2 Steam host snapshot without an in-game runtime or write access."""
from functools import cache
import re

import bl2_objects as objects
from deathtrap import PatchError
import independent_lobby
from party_gate import _array, _obj
import solo_bl2 as live


_KIND = "AttributeInitializationDefinition"
_PATH = "GD_Balance.WeightingPlayerCount.Enemy_Damage_PerPlayerPerPlaythroughByChampion"
_ATTRS = ("D_Attributes.GameProperties.NumberOfPlayers",
          "D_Attributes.Targetable.Targetable_Is_Champion",
          "D_Attributes.Balance.PlayThroughCount")
_HOST = "Attendi una partita stabile sul PC host."
_TABLE = "Tabella dei danni nemici non riconosciuta."
_class_hint = None

# API 1 owners registered by the built-in bridge and the Monitor's menu adapter.
# Function names come from the verified package inventory, never from a command.
_EVENT_OWNERS = frozenset("""
    Engine.PlayerController Engine.GameInfo Engine.BroadcastHandler
    WillowGame.WillowGameViewportClient WillowGame.WillowUIInteraction
    WillowGame.FrontendGFxMovie WillowGame.StatusMenuExGFxMovie
    WillowGame.FastTravelStationGFxMovie WillowGame.TextChatGFxMovie
    WillowGame.WillowPlayerController WillowGame.WillowPlayerPawn
    WillowGame.WillowAIPawn WillowGame.WillowPawn WillowGame.WillowGameInfo
    WillowGame.WillowCoopGameInfo WillowGame.WillowScrollingList
    WillowGame.WillowGFxMoviePressStart WillowGame.WillowVendingMachine
    WillowGame.WillowInteractiveObject
""".split())
_EVENT_ERROR = "Elenco degli eventi di BL2 non valido."
# Only follow a reflected SuperField when *both* ends are expected API 1
# owners. Never search a same-named method elsewhere in the game.
_EVENT_BASES = {
    "WillowGame.WillowPlayerController": "Engine.PlayerController",
    "WillowGame.WillowPlayerPawn": "WillowGame.WillowPawn",
    "WillowGame.WillowAIPawn": "WillowGame.WillowPawn",
    "WillowGame.WillowCoopGameInfo": "WillowGame.WillowGameInfo",
    "WillowGame.WillowGameInfo": "Engine.GameInfo",
}


def _check(ok, message=_HOST):
    if not ok:
        raise PatchError(message)


def _reader(s):
    # Bound the metadata cache to this read and follow inherited properties.
    @cache
    def fields(cls):
        _obj(s, cls, "Class")
        return dict(objects.properties(s, cls))

    def read(obj, name, *types):
        cls = s._uint(obj+0x34)
        for _ in range(16):
            if not cls:
                break
            prop = fields(cls).get(name)
            if prop:
                kind = s._class(prop)
                offset = s._uint(prop+0x60)
                _check(kind in types and 0x3C <= offset < 0x10000)
                addr = obj + offset
                if kind == "StructProperty":
                    return addr
                if kind == "ByteProperty":
                    return s._read(addr, 1)[0]
                return s._uint(addr)
            cls = s._uint(cls+0x48)
        raise PatchError("Campo di gioco non riconosciuto.")
    return read


def _roster(s, read):
    # As in party_gate, but observing extra seats does not require or grant
    # authorization to modify a five-player session.
    local, _ = _array(s, s.engine+0x48C, 1, 1)
    player = _obj(s, s._uint(local), "LocalPlayer")
    pc = _obj(s, s._uint(player+0x40), "WillowPlayerController")
    world = _obj(s, s._uint(pc+0xE0), "WorldInfo")
    mode = s._read(world+0x370, 1)[0]
    _check(mode in (0, 2) and s._uint(pc+0x66C) == player and not s._uint(world+0x284) & 0x80000)

    def actor(ptr, kind):
        _obj(s, ptr, kind)
        _check(s._uint(ptr+0xE0) == world and not s._uint(ptr+0xB8) & 0x10)
        return ptr

    gri = actor(s._uint(world+0x36C), "WillowGameReplicationInfo")
    game = actor(s._uint(world+0x398), "WillowCoopGameInfo")
    start, count = _array(s, gri+0x1C4, 1, 6)
    players = s._unpack(f"{count}I", start)
    host = s._uint(pc+0x194)
    _check((mode == 2 or count == 1) and host in players and len(set(players)) == count
           and read(game, "NumPlayers", "IntProperty") == count)
    effective = read(game, "EffectiveNumPlayers", "IntProperty")
    _check(effective <= 6 and not any(s._unpack("2I", game+0x48C)))
    pawn = actor(s._uint(pc+0x190), "WillowPlayerPawn")
    _check(s._uint(pawn+0x1B0) == pc and s._uint(pawn+0x3EC) == host)
    teams = []
    for pri in players:
        actor(pri, "WillowPlayerReplicationInfo")
        owner = actor(s._uint(pri+0xA4), "WillowPlayerController")
        _check(not s._uint(pri+0x1C4) & 0x346 and s._uint(owner+0x194) == pri
               and (owner == pc) == (pri == host))
        team = read(pri, "Team", "ObjectProperty")
        _check(team and s._class(team).endswith("TeamInfo"))
        actor(team, s._class(team))
        index = read(team, "TeamIndex", "ByteProperty", "IntProperty")
        _check(index <= 2)
        teams.append(index)
    return (pc, world, game, gri, pawn, mode, start), players, players.index(host), teams, effective


def _damage_class(s, pc):
    global _class_hint
    tag = s._uint(s._uint(pc+0x34)+0x34)

    def matches(i, obj):
        try:
            return (obj and s._uint(obj+0x34) == tag and s._name(obj) == _KIND
                    and s._uint(obj+0x20) == i and s._object(i) == obj
                    and objects.path(s, obj) == "Engine."+_KIND)
        except PatchError:
            return False

    hint = _class_hint
    if hint is not None and hint < s.count and matches(hint, s._object(hint)):
        return hint
    prefix = s._unpack(f"{min(s.count, 16000)}I", s.objects)
    for i, obj in enumerate(prefix):
        if matches(i, obj):
            _class_hint = i
            return i
    raise PatchError(_TABLE)


def _damage(s, read, pc):
    # _definition rechecks its cached object index before repeating a full scan.
    obj = s._definition(_damage_class(s, pc), _KIND, _PATH)
    _check(objects.path(s, obj) == _PATH, _TABLE)
    table = read(obj, "ConditionalInitialization", "StructProperty")
    _check(s._uint(table) & 1 and s._unpack("fIIf", table+16) == (0., 0, 0, 1.), _TABLE)
    rows, _ = _array(s, table+4, 16, 16)
    rules, operators = [], []
    for i in range(16):
        row = rows + 28*i
        base, attr, init, scale = s._unpack("fIIf", row)
        _check(0. < base < 10. and not attr and not init and scale == 1., _TABLE)
        expr, _ = _array(s, row+16, 3, 3)
        for j, expected in enumerate((i%4+1, i//4%2, i//8+1)):
            operand, op, usage, other, value = s._unpack("IBB2xIf", expr+16*j)
            _obj(s, operand, "AttributeDefinition")
            _check(objects.path(s, operand) == _ATTRS[j] and not usage and not other
                   and value == expected and (op == 0 or (j == 0 and i%4 == 3 and op == 5)), _TABLE)
            if j == 0:
                operators.append(op)
        rules.append(round(base, 6))
    _check(_array(s, table+4, 16, 16)[0] == rows and _obj(s, obj, _KIND) == obj, _TABLE)
    return rules, operators


def read_host(game_dir):
    """Read on demand. Slots follow PRI order, zero based. Never export identifiers."""
    with live._session(game_dir, change=False) as s:
        read = _reader(s)
        before = _roster(s, read)
        identity, players, slot, teams, effective = before
        limits = independent_lobby.read_limits(read, identity[2])
        rules, operators = _damage(s, read, identity[0])
        ping = [0 if i == slot else 4*read(p, "Ping", "ByteProperty") for i, p in enumerate(players)]
        _check(_roster(s, read) == before)
        _check(independent_lobby.read_limits(read, identity[2]) == limits)
        return dict(players=len(players), effective_players=effective, host_slot=slot,
                    team_indices=teams, ping_ms=ping, damage_rules=rules, damage_operators=operators,
                    **limits)


def _fname(text):
    """API 1 names are ASCII. UE3 can use different display casing."""
    return text.lower() if text.isascii() else ""


def _event_classes(s, pc, owners):
    """Use the same bounded class prefix as the damage lookup, without an instance scan."""
    controller = s._uint(pc+0x34)
    tag = s._uint(controller+0x34)
    _obj(s, tag, "Class")
    short = {name.split(".")[1].lower(): name for name in owners}
    classes = {}
    # The current host already identifies its class, even outside the prefix.
    local = "WillowGame.WillowPlayerController"
    if local in owners and _fname(objects.path(s, _obj(s, controller, "Class"))) == local.lower():
        classes[local] = controller
        del short[local.split(".")[1].lower()]
    if not short:
        return classes
    limit = min(s.count, 16000)
    for index, obj in enumerate(s._unpack(f"{limit}I", s.objects)[:limit]):
        try:
            if not obj or s._uint(obj+0x34) != tag:
                continue
            owner = short.get(_fname(s._name(obj)))
            if (owner and s._uint(obj+0x20) == index
                    and _fname(objects.path(s, _obj(s, obj, "Class"))) == owner.lower()):
                classes[owner] = obj if owner not in classes else None
        except PatchError:
            continue
    return classes


def _declared(s, cls, owner, wanted):
    # Follow the same Children/Next links as objects.properties. Large controller
    # classes can include thousands of fields in addition to the target methods.
    _check(_fname(objects.path(s, _obj(s, cls, "Class"))) == owner.lower())
    member = first = s._uint(cls+0x4C)
    seen, matches = set(), {}
    limit = 4096 if owner == "WillowGame.WillowPlayerController" else 2048
    for _ in range(limit):
        if not member:
            break
        _check(member not in seen and not member%4 and s._uint(member+0x28) == cls)
        seen.add(member)
        # Compare the exact unnumbered FName, ignoring its display casing.
        # A conflicting property or duplicate declaration blocks inheritance.
        name = _fname(s._name(member))
        if name in wanted and not s._uint(member+0x30):
            matches[name] = member if name not in matches and s._class(member) == "Function" else None
        member = s._uint(member+0x3C)
    _check(not member and first == s._uint(cls+0x4C)
           and _fname(objects.path(s, _obj(s, cls, "Class"))) == owner.lower())
    confirmed = set()
    for name, obj in matches.items():
        try:
            if (obj and s._uint(obj+0x28) == cls and not s._uint(obj+0x30)
                    and _fname(s._name(_obj(s, obj, "Function"))) == name):
                confirmed.add(name)
        except PatchError:
            continue
    return confirmed, matches.keys()


def _event_members(s, cls, owner, wanted):
    remaining = {name.lower() for name in wanted}
    confirmed, links = set(), []
    current = owner
    for _ in range(3):
        try:
            found, declared = _declared(s, cls, current, remaining)
            confirmed.update(found)
            remaining.difference_update(declared)
            if not remaining or current not in _EVENT_BASES:
                break
            parent = s._uint(cls+0x48)
            if not parent:
                break
            links.append((cls, parent))
            cls, current = parent, _EVENT_BASES[current]
        except PatchError:
            break
    _check(all(s._uint(child+0x48) == parent for child, parent in links))
    return [owner+":"+name for name in wanted if name.lower() in confirmed]


def inspect_events(game_dir, names):
    """Confirm only declared metadata, never whether an event can be delivered."""
    _check(type(names) is tuple and len(names) <= 64, _EVENT_ERROR)
    wanted = {}
    for name in names:
        _check(type(name) is str and len(name) <= 160, _EVENT_ERROR)
        owner, _, method = name.partition(":")
        _check(owner in _EVENT_OWNERS and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,95}", method),
               _EVENT_ERROR)
        wanted.setdefault(owner, set()).add(method)
    if not wanted:
        return ()
    with live._session(game_dir, change=False) as s:
        read = _reader(s)
        before = _roster(s, read)
        pc, world = before[0][:2]
        level = _obj(s, s._uint(world+0x420), "Level")
        _check(not s._uint(world+0x418))
        confirmed = set()
        for owner, cls in _event_classes(s, pc, wanted).items():
            if cls:
                try:
                    confirmed.update(_event_members(s, cls, owner, wanted[owner]))
                except PatchError:
                    continue
        _check(_roster(s, read) == before and not s._uint(world+0x418)
               and _obj(s, s._uint(world+0x420), "Level") == level)
        return tuple(name for name in names if name in confirmed)
