"""Read one BL2 Steam host snapshot without an in-game runtime or write access."""
from functools import cache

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
