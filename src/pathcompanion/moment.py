"""En qué momento del plan se puede llevar un objeto y si compensa entonces, aunque solo sea por un tiempo. Solo calcula."""
from dataclasses import dataclass, replace

from pathcompanion.affixes import base_name
from pathcompanion.attributes import Coming, put, wear
from pathcompanion.kept import PREFIX, is_final
from pathcompanion.upgrades import goal_at, item_lines, penalty
from pathcompanion.verdict import judge, judge_in, listed, required_level

_ORDER = ("now", "later", "maybe", "no", "never", "")


@dataclass
class _Stage:
    """Un momento del plan. «worn» es el equipo de entonces sin las piezas que ocuparían el lugar del objeto."""
    level: int
    index: int  # estado del árbol
    worn: dict
    coming: Coming | None = None  # la pieza de la build que se pone en ese momento
    replaces: bool = False  # si es la que ocupa el lugar del objeto


def advise(item, me, plan, goal, quests=None):
    """[Verdict] por hueco, con «advice», «when» y «moments», de lo más recomendable a lo que menos."""
    found = [v if v.settled else _advise(v, item, me, plan, goal, quests) for v in judge(item, me, plan, goal, quests)]
    return sorted(found, key=lambda v: (_ORDER.index(v.when), v.temporary, -v.gain))


def _stages(outfit, slot, piece, needed, skip):
    """Los momentos del plan por orden, con uno al llegar al nivel que exige el objeto."""
    states, worn = outfit.states, outfit.worn
    stages = [_Stage(states[0].level, 0, worn)]

    def advance(index):
        for i in range(stages[-1].index + 1, index + 1):
            stages.append(_Stage(max(stages[-1].level, states[i].level), i, worn))

    for coming in outfit.queue(slot):
        if coming in skip:
            continue
        advance(coming.first)
        after = put(worn, coming.slot, coming.piece)
        replaces = coming.slot == slot or coming.slot not in put(after, slot, piece)
        worn = worn if replaces else after
        stages.append(_Stage(max(stages[-1].level, coming.level), stages[-1].index, worn, coming, replaces))
    advance(len(states) - 1)
    if all(stage.level != needed for stage in stages) and needed > stages[0].level:
        place = next((n for n, s in enumerate(stages) if s.level > needed), len(stages))
        stages.insert(place, _Stage(needed, stages[place - 1].index, stages[place - 1].worn))
    return stages


def _name(coming):
    return coming.piece.name.removeprefix(f"{coming.slot}: ")


def _advise(now, item, me, plan, goal, quests):
    outfit, slot, needed = plan.outfit, now.slot, required_level(item)
    piece = wear(item.name or item.base, item.item_class, base_name(item), item_lines(item))
    # Si ya está guardado, el plan cuenta con él; y si es la pieza de la build, no la espera.
    skip = [c for c in outfit.coming if c.slot == slot and c.key.startswith(PREFIX) and c.piece.name == piece.name]
    if is_final(item, slot, plan.targets.get(slot)):
        skip += [c for c in outfit.queue(slot) if c.slot == slot and c not in skip][:1]
    stages = _stages(outfit, slot, piece, needed, skip)

    def lack(stage):
        """Lo que falta por culpa de esta pieza, no lo que ya faltaría sin ella. None si aún no se tiene el nivel."""
        if stage.level < needed:
            return None
        spare = stage.index > 0 or stage.level > me.level
        had = outfit.lack(stage.worn, stage.index, stage.index, spare)
        missing = outfit.lack(put(stage.worn, slot, piece), stage.index, stage.index, spare)
        return {a: n for a, n in missing.items() if n > had.get(a, 0)}

    lacking, judged = [lack(stage) for stage in stages], {(goal_at(goal, me.level) // 5, penalty(me.level)): now}

    def judge_at(level):
        """Con el nivel solo cambian las resistencias que hacen falta."""
        key = goal_at(goal, level) // 5, penalty(level)  # de cinco en cinco puntos: con menos, la respuesta no cambia
        if key not in judged:
            judged[key] = judge_in(item, slot, replace(me, level=level), plan, goal, quests)
        return judged[key]

    possible = [n for n, missing in enumerate(lacking) if missing == {}]
    if not possible:
        return _never(now, judge_at(max(me.level, needed)), stages, lacking)
    start = next((n for n in possible if judge_at(stages[n].level).useful), None)
    useful = start is not None
    start = start if useful else possible[0]
    stage = stages[start]
    found = replace(judge_at(stage.level), moments=[], level=stage.level if stage.level > me.level else 0)
    when = _since(stages, lacking, start, me.level)
    replaced = next((n for n, s in enumerate(stages) if s.replaces), None)
    if not useful:
        found.when = "no"
        reason = "it is not worth it" if found.kind == "worse" or found.gain < 0 else \
            "it gains about as much as it loses" if found.kind == "mixed" else "it changes little"
        found.advice = f"You {'can' if when == 'now' else 'could'} wear it {when}, but {reason}"
        found.moments = list(now.problems)
        return found

    if start:
        found.moments += now.problems or [("Not worth it before then", "You need more resistances as you level up", "")]
    broken = next((n for n in range(start + 1, len(stages)) if lacking[n]), None)
    if replaced is not None and replaced <= start:
        found.when, found.temporary = "maybe", True
        found.advice = f"Worth wearing {when}, only if you do not have {_name(stages[replaced].coming)} by then"
        return found
    found.when, found.advice = "now" if when == "now" else "later", f"Worth wearing {when}"
    if broken is not None and (replaced is None or broken < replaced):
        end, missing = stages[broken], listed(lacking[broken])
        until = f"you equip {_name(end.coming)}" if end.coming else f"level {end.level}" if end.level > stage.level else "you reassign passives"
        found.temporary, found.advice = True, f"{found.advice}, but only until {until}"
        found.moments.append((f"Then you would lack {missing}" if missing else "Then you could not hold it with your other weapon",
                              f"Keep {found.current} and put it back on by then" if found.current else "Take it off by then", "worse"))
    elif replaced is not None:
        end, worn = stages[replaced], me.equipment.get(stages[replaced].coming.slot)
        again = worn and worn.name == end.coming.piece.name  # la que ya lleva cumple lo que la build pide más adelante
        found.temporary = True
        found.advice += f", until level {end.level}" if again else f", until you get {_name(end.coming)}"
        found.moments.append((f"Keep {worn.name}: your build needs it later" if again else "Then your build uses that one",
                              f"From level {end.level}" if end.level > me.level else "You are already high enough level for that one", ""))
    return found


def _since(stages, lacking, start, level):
    """Desde cuándo, para acabar una frase."""
    stage = stages[start]
    if not start:
        return "now"
    if stage.coming and not stage.replaces and lacking[start - 1]:
        return f"once you equip {_name(stage.coming)}"
    return f"from level {stage.level}" if stage.level > level else "after reassigning passives"


def _never(now, then, stages, lacking):
    """Con el nivel que exige siempre faltaría algo: se dice el momento en que menos."""
    _, stage, missing = min(((sum(m.values()), s, m) for s, m in zip(stages, lacking) if m), key=lambda found: found[0])
    found = replace(then, when="never", moments=list(now.problems), level=0)
    amount = listed(missing)
    found.advice = "Your plan never gives you enough attributes to wear it" if amount else "Your plan never lets you hold it with your other weapon"
    if amount:
        when = f"At level {stage.level}" if stage.level > stages[0].level else "After reassigning passives" if stage.index else "Now"
        found.moments.append((f"At best you would lack {amount}", f"{when}. Get it from another piece to be able to wear it", "worse"))
    return found
