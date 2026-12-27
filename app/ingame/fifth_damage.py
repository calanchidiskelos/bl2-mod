"""Extend only the four-player damage branches while extra seats are open."""
from time import monotonic

from .lobby import _identity


_PATH = "GD_Balance.WeightingPlayerCount.Enemy_Damage_PerPlayerPerPlaythroughByChampion"
_ATTRS = ("D_Attributes.GameProperties.NumberOfPlayers",
          "D_Attributes.Targetable.Targetable_Is_Champion",
          "D_Attributes.Balance.PlayThroughCount")
_EQUAL, _AT_LEAST = 0, 5  # Engine.AttributeExpression.EComparisonOperator
_ROWS = (3,7,11,15)
_ON = "Danni nemici · verificate le quattro regole per i posti extra."
_OFF = "Danni nemici · correzione del quinto posto disattivata."
_WAIT = "Danni nemici · tabella per i posti extra non confermata."
_RETRY = "Danni nemici · ripristino da verificare."


def _constant(value):
    if (value.BaseValueAttribute is not None or value.InitializationDefinition is not None
            or value.BaseValueScaleConstant!=1.):
        raise ValueError
    return value.BaseValueConstant


def _expression(table,index):
    """Identify the exact branch before changing or undoing its comparison."""
    row = table.ConditionalExpressionList[index]
    parts = row.Expressions
    if len(parts)!=3 or not 0.<_constant(row.BaseValueIfTrue)<10.:
        raise ValueError
    expected = (index%4+1,index//4%2,index//8+1)
    for j,expr in enumerate(parts):
        if (expr.AttributeOperand1._path_name()!=_ATTRS[j] or expr.Operand2Usage!=0
                or expr.AttributeOperand2 is not None or expr.ConstantOperand2!=expected[j]
                or (j and expr.ComparisonOperator!=_EQUAL)):
            raise ValueError
    return parts[0]


def _set(definition,index,op):
    expr = _expression(definition.ConditionalInitialization,index)
    expr.ComparisonOperator = type(expr.ComparisonOperator)(op)
    # Re-read through the definition so a detached SDK copy never counts as success.
    if _expression(definition.ConditionalInitialization,index).ComparisonOperator!=op:
        raise ValueError


class FifthDamage:
    """Game thread only. Never substitute a fake player count or edit an enemy."""
    def __init__(self):
        self._weak = None
        self._owned = set()
        self._next = 0.
        self._status = None
        self._session = None

    def _report(self,status):
        if self._status!=status:
            self._status = status
            return status

    def _restore(self):
        try:
            definition = self._weak() if self._weak is not None else None
        except Exception:
            return False
        if definition is None:
            self._owned.clear()
        for index in tuple(self._owned):
            try:
                expr = _expression(definition.ConditionalInitialization,index)
                if expr.ComparisonOperator==_AT_LEAST:
                    _set(definition,index,_EQUAL)
                self._owned.remove(index)
            except Exception:
                # Continue restoring the other rows. Retry this one on the next poll.
                pass
        if not self._owned:
            self._weak = None
        return not self._owned

    def _apply(self,sdk):
        definition = sdk.find_object("Engine.AttributeInitializationDefinition",_PATH)
        if (definition is None or definition.Class.Name!="AttributeInitializationDefinition"
                or definition._path_name()!=_PATH):
            raise ValueError
        if self._weak is not None and self._weak()!=definition and not self._restore():
            raise ValueError
        table = definition.ConditionalInitialization
        if (not table.bEnabled or len(table.ConditionalExpressionList)!=16
                or _constant(table.DefaultBaseValue)!=0.):
            raise ValueError
        pending = []
        for i in range(16):
            op = _expression(table,i).ComparisonOperator
            if op==_EQUAL:
                if i in _ROWS:
                    pending.append(i)
            elif op!=_AT_LEAST or i not in _ROWS:
                raise ValueError
        if pending:
            self._weak = sdk.unreal.WeakPointer(definition)
            if self._weak()!=definition:
                raise ValueError
            for i in pending:
                self._owned.add(i)
                _set(definition,i,_AT_LEAST)

    def update(self,get_pc,sdk,lobby):
        session = lobby.identity if lobby is not None and lobby.active is True else None
        if session is None and self._session is None and not self._owned:
            return
        now = monotonic()
        if session==self._session and now<self._next:
            return
        self._next = now+2.
        try:
            if session!=self._session:
                if not self._restore():
                    return self._report(_RETRY)
                self._session = session
            if session is None:
                return self._report(_OFF)
            pc = get_pc()
            game = pc.WorldInfo.Game
            if (_identity(pc)!=session or game.MaxPlayers not in (5,6)
                    or not 1<=game.NumPlayers<=game.MaxPlayers
                    or game.EffectiveNumPlayers>game.MaxPlayers or pc.bReturningToMenu):
                raise ValueError
            if len(pc.WorldInfo.PreparingLevelNames):
                return
            self._apply(sdk)
            return self._report(_ON)
        except Exception:
            return self._report(_WAIT if self._restore() else _RETRY)
