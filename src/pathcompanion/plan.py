"""Plan por fases para acercar el personaje a una build del planificador. Solo calcula: no lee ni escribe archivos."""
from dataclasses import dataclass, field

from pathcompanion.affixes import template
from pathcompanion.builds import entry_title, field_text, plain_text
from pathcompanion.passives import MAX_LEVEL, Budget, Move, connected, find_gem, gear_level, load_tree, plan_route

# Nivel orientativo para superar cada prueba, que da dos puntos de ascendencia. El juego exige nivel a la zona, no al personaje.
TRIAL_LEVELS = (22, 45, 65, 75)
SLOTS = {("Weapon1", 0): "Weapon 1", ("Offhand1", 0): "Weapon 2", ("Weapon2", 0): "Weapon 1 Swap", ("Offhand2", 0): "Weapon 2 Swap",
         ("Weapon3", 0): "Weapon 1 Set 3", ("Offhand3", 0): "Weapon 2 Set 3", ("Helm1", 0): "Helmet", ("BodyArmour1", 0): "Body Armour",
         ("Gloves1", 0): "Gloves", ("Boots1", 0): "Boots", ("Amulet1", 0): "Amulet", ("Belt1", 0): "Belt",
         ("Ring1", 0): "Ring 1", ("Ring2", 0): "Ring 2", ("Ring3", 0): "Ring 3",
         ("Flask1", 0): "Flask 1", ("Flask1", 1): "Flask 2", **{("Flask1", n + 1): f"Charm {n}" for n in range(1, 7)},
         **{("Charm1", n): f"Charm {n + 1}" for n in range(6)}}


@dataclass
class Step:
    key: str  # identifica el paso aunque se recalcule el plan
    title: str
    detail: str = ""
    lines: list[tuple[str, str]] = field(default_factory=list)
    entry: dict | None = None  # elemento de la build que consigue
    ascending: list[int] = field(default_factory=list)  # pasivas de ascendencia que asigna
    level: int = 0  # si hay que esperar a un nivel posterior al actual


@dataclass
class Phase:
    title: str
    detail: str
    steps: list[Step]
    level: int
    passives: dict[int, int]  # árbol al terminar la fase
    moves: list[Move] = field(default_factory=list)
    gold: int = 0  # coste aproximado de lo que se devuelve


@dataclass
class Plan:
    phases: list[Phase]
    notes: list[str]
    progress: list[tuple[str, int, int]]  # (qué, conseguido, total)
    passives: dict[int, int]  # árbol de partida
    warning: str = ""  # problema con la clase
    level: int = 1  # el del personaje al hacer el plan
    ascendancy: str = ""  # identificador de la que tendrá
    ascended: list[int] = field(default_factory=list)  # pasivas de ascendencia que ya tiene y conserva


@dataclass
class _Wanted:
    entry: dict
    start: int
    end: int

    @property
    def until(self):
        return f"Hasta el nivel {self.end}" if self.end < MAX_LEVEL else ""


def _wanted(entries, level=0):
    """Elementos con sus niveles, sin los que ya no hacen falta a este nivel. Un nivel suelto significa «desde ese nivel»."""
    found = []
    for entry in entries:
        value = entry.get("level_interval")
        numbers = [n for n in (value if isinstance(value, list) else [value]) if isinstance(n, int)]
        item = _Wanted(entry, numbers[0] if numbers else 0, numbers[1] if len(numbers) > 1 else MAX_LEVEL)
        if item.end >= level:
            found.append(item)
    return found


def _count(number, one, many):
    return f"{number} {one if number == 1 else many}"


def _pool(weapon_set):
    return f"del conjunto de armas {weapon_set}" if weapon_set else "comunes"


def _gold(amount):
    """Cantidad redondeada para leerla de un vistazo: 48 300."""
    step = 10 ** max(0, len(str(amount)) - 3)
    return f"{round(amount / step) * step:,}".replace(",", "\u202f")


def gem_name(gem_id):
    gem = find_gem(gem_id)
    return gem.name if gem else entry_title({"id": gem_id})


def make_plan(character, data, size=10, quests=None):
    """character es un pob.Build con el equipo interpretado; data, el contenido de un .build; size, pasivas nuevas por fase;
    quests, los puntos de pasivas conseguidos en misiones, o None para suponerlas hechas."""
    return _Planner(character, data, size, quests).plan()


class _Planner:
    def __init__(self, character, data, size, quests):
        self.tree = load_tree()
        self.me = character
        self.data = data
        self.size = size
        self.quests = quests
        self.warning = ""
        self.notes = []
        self.progress = []
        self.ascendancy = self.tree.find_ascendancy(character.ascendancy)
        wanted = data.get("ascendancy")
        self.wanted_ascendancy = self.tree.find_ascendancy(wanted) if isinstance(wanted, str) else ""
        self.texts = {}  # pasiva -> nota del autor
        self.returned_ascendancy = set()

    def plan(self):
        current, current_ascendancy = self._split(self.me.passives)
        target, target_ascendancy = self._split(self._target_passives())
        if not self.me.passives and target:
            self.notes.append("No se conocen las pasivas del personaje, y el plan parte de cero. Vuelve a importarlo desde Path of Building.")
        self._check_class(target_ascendancy)
        ascending = self._ascendancy_steps(current_ascendancy, target_ascendancy)
        # Los puntos y conjuntos de armas que da la ascendencia son los de la que se va a tener.
        keeps = not self.same_class or not target_ascendancy and self.ascendancy == self.wanted_ascendancy
        moves, start_tree = self._route(current, target, current_ascendancy if keeps else target_ascendancy, ascending)

        skills, unused = self._skill_steps()
        gear = self._gear_steps()
        weapons = [(level, step) for level, step, weapon in gear if weapon]
        others = [(level, step) for level, step, weapon in gear if not weapon]
        now = self.me.level

        def ready(steps):
            return [step for level, step in steps if level <= now]

        respec, later = [m for m in moves if m.level <= now], [m for m in moves if m.level > now]
        price = self._respec_price(now)
        lost = self.tree.ascendancy_factor * self._cost(self.returned_ascendancy) + len(current) - len(start_tree)
        title, detail = self._ascendancy_title()
        phases = [Phase("Habilidades y armas", "Consíguelas antes de tocar el árbol.", ready(skills) + ready(weapons), now, start_tree),
                  Phase(title, detail, ready(ascending), now, start_tree, gold=lost * price)]
        chunks = self._chunks(respec)
        for chunk in chunks:
            number = f" ({len(phases) - 1} de {len(chunks)})" if len(chunks) > 1 else ""
            phases.append(self._tree_phase(f"Reasigna pasivas{number}", chunk, "Con tu nivel actual."))
        tree_now = respec[-1].taken if respec else start_tree
        phases.append(Phase("Resto del equipo", "Cambia cada pieza cuando tengas una mejor.", ready(others), now, tree_now))
        growth = [self._tree_phase("", chunk, "") for chunk in self._chunks(later)]
        self._add_later(growth, [s for s in (*skills, *weapons, *ascending, *others) if s[0] > now], tree_now)
        phases += growth
        last = phases[-1]
        phases.append(Phase("Últimos ajustes", "", unused, last.level, last.passives))
        for phase in phases:
            if phase.gold:
                place = self._levels(phase.moves[0].level, phase.level).lower() if phase.moves else f"nivel {now}"
                phase.detail = f"{phase.detail} Lo que devuelves cuesta unos {_gold(phase.gold)} de oro ({place}).".strip()
        if total := sum(p.gold for p in phases):
            self.notes.append(f"Devolver pasivas costará en total unos {_gold(total)} de oro. El precio de cada una sube con el nivel, "
                              f"y cada una de ascendencia vale por {self.tree.ascendancy_factor}.")
        ascendancy = self.wanted_ascendancy if self.same_class and self.wanted_ascendancy else self.ascendancy
        kept = sorted(current_ascendancy - self.returned_ascendancy)
        return Plan([p for p in phases if p.steps], self.notes, self.progress, start_tree, self.warning, now, ascendancy, kept)

    def _respec_price(self, level):
        return self.tree.respec[level - 1]

    # Pasivas

    def _target_passives(self):
        wanted = _wanted(self.data.get("passives", []))
        end = max((w.end for w in wanted), default=0)
        found, unknown = {}, []
        self.starts = {}
        for item in wanted:
            if item.end < end:
                continue  # solo sirve mientras se sube de nivel
            node = self.tree.by_id.get(item.entry["id"])
            if node is None:
                unknown.append(item.entry["id"])
                continue
            weapon_set = item.entry.get("weapon_set")
            weapon_set = weapon_set if weapon_set in (1, 2, 3) else 0  # PoB también escribe el tercero
            found[node] = weapon_set if found.get(node, weapon_set) == weapon_set else 0
            self.starts[node] = item.start
            self.texts[node] = plain_text(item.entry)
        if unknown:
            self.notes.append(f"{_count(len(unknown), 'pasiva', 'pasivas')} sin reconocer, fuera del plan: "
                              f"{', '.join(unknown[:5])}{'…' if len(unknown) > 5 else ''}")
        return found

    def _split(self, passives):
        """(árbol común, ascendencia), sin lo que no cuesta puntos ni se asigna: inicios, premios de misiones y unciones."""
        main, ascendancy, anointed = {}, set(), []
        for node, weapon_set in passives.items():
            info = self.tree.nodes.get(node)
            if not info or "s" in info.flags:
                continue
            if info.ascendancy:
                ascendancy.add(node)
            elif not info.near and "f" not in info.flags:
                anointed.append(node)
            elif "f" not in info.flags:
                main[node] = weapon_set
        if passives is not self.me.passives:
            for node in anointed:
                if node not in self.me.passives:
                    self.notes.append(f"«{self.tree.nodes[node].name}» no está en el árbol: se consigue ungiendo el amuleto.")
        return main, ascendancy

    def _line(self, node, weapon_set=0):
        name, stats = self.tree.text(node, self.ascendancy, self.me.class_name)
        where = f"Conjunto de armas {weapon_set}" if weapon_set else ""
        return name, " · ".join(filter(None, (where, stats, self.texts.get(node))))

    def _cost(self, nodes):
        return sum("f" not in self.tree.nodes[n].flags for n in nodes)

    def _check_class(self, target_ascendancy):
        """La clase no se puede cambiar en el juego: si no coincide, se avisa y la ascendencia queda fuera."""
        if not self.wanted_ascendancy and target_ascendancy:
            owner = self.tree.nodes[min(target_ascendancy)].ascendancy
            self.wanted_ascendancy = owner if owner in self.tree.ascendancies else ""
        mine = self.me.class_name
        self.same_class = True
        if mine not in self.tree.starts:
            self.warning = "No se reconoce la clase de tu personaje: el plan no incluye las pasivas ni la ascendencia."
            self.same_class = False
        elif not self.wanted_ascendancy:
            self.warning = f"La build no indica su clase. Comprueba que sea para {mine} antes de seguir el plan."
        elif (wanted := self.tree.ascendancies[self.wanted_ascendancy][1]) != mine:
            self.warning = (f"Esta build es para {wanted} y tu personaje es {mine}. La clase no se puede cambiar: "
                            "el plan solo se acerca a su árbol, sin la ascendencia. Para seguirla entera necesitas otro personaje.")
            self.same_class = False

    def _ascendancy_title(self):
        name, new = (self.tree.ascendancies.get(i, ("", ""))[0] for i in (self.ascendancy, self.wanted_ascendancy))
        if not new or self.ascendancy == self.wanted_ascendancy:
            return "Ascendencia", ""
        return ("Cambia de ascendencia", f"De {name} a {new}.") if name else ("Elige tu ascendencia", f"La de la build es {new}.")

    def _ascendancy_steps(self, current, target):
        new = self.wanted_ascendancy
        if not self.same_class or not new:
            return []
        name = self.tree.ascendancies[new][0]
        target = {n for n in target if self.tree.nodes[n].ascendancy == new}
        if target:
            self.progress.append(("Ascendencia", self._cost(current & target), self._cost(target)))
        points, now = self._cost(current), self.me.level
        first = max(now, TRIAL_LEVELS[0])
        steps = []  # (nivel, paso)
        if new != self.ascendancy:
            self.returned_ascendancy = set(current)
            if self.ascendancy:
                steps.append((now, Step(
                    f"trial:{new}", "Supera una prueba de ascendencia",
                    "Mejor una de la misma categoría que la última que te dio puntos: con una inferior puede no salir la opción de cambiar.")))
                if current:
                    steps.append((now, Step(
                        f"ascend-clear:{sorted(current)}", f"Devuelve {_count(points, 'punto', 'puntos')} de {self.me.ascendancy}",
                        "Todos. Hazlo al terminar la prueba, con el personaje que hay junto al altar, para no superarla sin tus bonificaciones.",
                        [self._line(n) for n in sorted(current)])))
                steps.append((now, Step(f"ascend:{new}", f"Elige {name} en el altar",
                                        "Con ningún punto asignado aparece «Change». Conservas los puntos ganados.")))
            else:
                steps += [(first, Step(f"trial:{new}", "Supera tu primera prueba de ascendencia")),
                          (first, Step(f"ascend:{new}", f"Elige {name} en el altar"))]
        elif target and (surplus := sorted(current - target)):
            self.returned_ascendancy = set(surplus)
            steps.append((now, Step(f"ascend-out:{surplus}", f"Devuelve {_count(self._cost(surplus), 'punto', 'puntos')} de ascendencia", "",
                                    [self._line(n) for n in surplus])))
        if missing := target - current:
            # Desde el inicio hacia fuera, que es como se pueden asignar.
            queue = [self.tree.starts[new]]
            for node in queue:
                queue += [n for n in sorted(self.tree.nodes[node].near) if n in target and n not in queue]
            groups, spent = {}, self._cost(current & target)
            for node in dict.fromkeys(n for n in (*queue, *sorted(target)) if n in missing):
                spent += self._cost([node])
                # Los que ya tiene, ahora; los demás, de dos en dos con cada prueba.
                trial = 0 if spent <= points else min((spent + 1) // 2, len(TRIAL_LEVELS))
                groups.setdefault(trial, []).append(node)
            for trial, nodes in groups.items():
                detail = f"Los da la {trial}.ª prueba, que se suele superar hacia el nivel {TRIAL_LEVELS[trial - 1]}." if trial else ""
                cost = self._cost(nodes)
                steps.append((max(now, TRIAL_LEVELS[trial - 1]) if trial else now, Step(
                    f"ascend-in:{nodes}", f"Asigna {_count(cost, 'punto', 'puntos')} de {name}" if cost else f"Elige las opciones de {name}", detail,
                    [self._line(n) for n in nodes], ascending=nodes)))
        return steps

    def _route(self, current, target, unlocked, ascending):
        """(pasos por el árbol, árbol de partida)"""
        start = self.tree.starts.get(self.me.class_name)
        if start is None or not target:
            return [], current
        now = self.me.level
        order = {n: level if level > now else 0 for n, level in self.starts.items()}
        nodes = [self.tree.nodes[n] for n in unlocked]
        budget = Budget(self.quests, sum(n.points for n in nodes), sum(n.special for n in nodes), 3 if any("w" in n.flags for n in nodes) else 2)
        if lost := {n: s for n, s in current.items() if s > budget.sets}:
            # Al dejar la ascendencia que da el tercer conjunto, sus pasivas también se pierden.
            current = {n: s for n, s in current.items() if n not in lost}
            ascending.insert(min(1, len(ascending)), (now, Step(
                f"out:{sorted(lost)}", f"Devuelve {_count(len(lost), 'pasiva', 'pasivas')} {_pool(3)}", "Ese conjunto solo existe con los puntos de ascendencia que vas a cambiar.",
                [self._line(n, s) for n, s in lost.items()])))
        if over := sum(s > budget.sets for s in target.values()):
            self.notes.append(f"La build tiene {_count(over, 'pasiva', 'pasivas')} de un tercer conjunto de armas, que su ascendencia no da.")
        route = plan_route(self.tree, start, now, current, target, order, unlocked, budget)
        numbers = sorted({0, *target.values()})
        self.progress[:0] = [
            ("Pasivas" if len(numbers) == 1 else f"Pasivas {_pool(number)}",
             sum(current.get(n) == s for n, s in target.items() if s == number), sum(s == number for s in target.values()))
            for number in numbers if number in target.values()]
        free = {n: points for n, points in budget.free(current, now).items() if points}
        if free and current:
            parts = [f"{points} {_pool(n)}" if n else f"{points} para cualquier pasiva" for n, points in free.items()]
            self.notes.append(f"Puntos de pasivas sin gastar con los que cuenta el plan: {', '.join(parts)}." + (
                " Suponen las misiones hechas: si no, cámbialo en «Opciones»." if self.quests is None else ""))
        if route.links:
            self.notes.append(f"Se añaden {_count(len(route.links), 'pasiva', 'pasivas')} de enlace que la build no incluye.")
        if route.left:
            self.notes.append(f"{_count(len(route.left), 'pasiva de la build se queda', 'pasivas de la build se quedan')} fuera: "
                              "no caben en los puntos comunes o en los de su conjunto de armas a nivel 100, o no se pueden alcanzar.")
        if route.spare:
            self.notes.append(f"Conservas {_count(len(route.spare), 'pasiva', 'pasivas')} que la build no usa, porque te sobran puntos.")
        return route.moves, current

    def _chunks(self, moves):
        chunks = []
        for move in moves:
            if not chunks or sum(len(m.added) for m in chunks[-1]) >= self.size:
                chunks.append([])
            chunks[-1].append(move)
        return chunks

    def _tree_phase(self, title, moves, detail):
        steps, loose = [], {}
        together = self._all_removed(moves)
        for index, move in enumerate(moves):
            removed = move.removed if together is None else {} if index else together
            # Cada conjunto de armas tiene sus puntos. Las comunes van las últimas, porque pueden sostener a las otras.
            for number in sorted(set(removed.values()), key=lambda s: (not s, s)):
                pool = [n for n, s in removed.items() if s == number]
                one, many = ("pasiva común", "pasivas comunes") if not number else (f"pasiva {_pool(number)}", f"pasivas {_pool(number)}")
                steps.append(Step(f"out:{number}:{sorted(pool)}", f"Devuelve {_count(len(pool), one, many)}",
                                  ", ".join(dict.fromkeys(self._line(n)[0] for n in pool)), [self._line(n) for n in pool]))
            if self.tree.nodes[move.goal].is_goal:
                name = self._line(move.goal)[0]
                steps.append(Step(f"in:{move.goal}:{move.added[move.goal]}", f"Llega a {name}", self._price(move.added),
                                  [self._line(n, s) for n, s in move.added.items()]))
            else:  # las pequeñas sueltas van juntas al final de la fase
                loose.update(move.added)
        if loose:
            names = ", ".join(dict.fromkeys(self._line(n)[0] for n in loose))
            steps.append(Step(f"in:{sorted(loose)}", f"Completa {_count(len(loose), 'pasiva pequeña', 'pasivas pequeñas')}", f"{self._price(loose)} · {names}",
                              [self._line(n, s) for n, s in loose.items()]))
        first, last = moves[0].level, moves[-1].level
        gold = sum(len(m.removed) * self._respec_price(m.level) for m in moves)
        return Phase(title or self._levels(first, last), detail, steps, last, moves[-1].taken, moves, gold)

    @staticmethod
    def _price(added):
        """Puntos que cuesta, por conjunto de armas si no son todos comunes."""
        sets = list(added.values())
        if not any(sets):
            return _count(len(sets), "punto común", "puntos comunes")
        return " y ".join(f"{sets.count(n)} {_pool(n) if n else 'común' if sets.count(n) == 1 else 'comunes'}" for n in sorted(set(sets)))

    def _all_removed(self, moves):
        """Todo lo que se devuelve en la fase, si se puede hacer de una vez al empezarla; si no, None."""
        removed = {n: s for m in moves for n, s in m.removed.items()}
        before = {n: s for n, s in moves[0].taken.items() if n not in moves[0].added} | moves[0].removed
        rest = {n: s for n, s in before.items() if n not in removed}
        start = self.tree.starts[self.me.class_name]
        lost = len(before) - len(connected(self.tree, start, before))
        valid = removed.items() <= before.items() and len(rest) - len(connected(self.tree, start, rest)) <= lost
        return removed if valid else None

    @staticmethod
    def _levels(first, last):
        return f"Nivel {first}" if first == last else f"Niveles {first} a {last}"

    def _add_later(self, phases, waiting, tree):
        """Reparte lo que exige más nivel del actual entre las fases que llegan a él, o crea las que falten."""
        for level, step in sorted(waiting, key=lambda w: w[0]):
            phase = next((p for p in phases if p.level >= level), None)
            if not phase:
                phase = Phase(self._levels(level, level), "", [], level, phases[-1].passives if phases else tree)
                phases.append(phase)
            step.level = level
            step.detail = " · ".join(filter(None, (f"Desde el nivel {level}", step.detail)))
            phase.steps.append(step)

    # Habilidades

    def _skill_steps(self):
        """([(nivel, paso)], [paso con lo que la build no usa])"""
        mine = [(gem_name(s.gem), [gem_name(g) for g in s.supports]) for s in self.me.skills]
        steps, used, have = [], set(), 0
        wanted = _wanted(self.data.get("skills", []), self.me.level)
        for item in wanted:
            gem_id = item.entry["id"]
            name, gem = gem_name(gem_id), find_gem(gem_id)
            supports = [(gem_name(s.entry["id"]), " · ".join(filter(None, (s.until, plain_text(s.entry)))), s.start)
                        for s in _wanted(item.entry.get("support_skills", []), self.me.level)]
            names = [s[0] for s in supports]
            same = [(sum(g in names for g in gems), gems) for n, gems in mine if n == name]
            used.add(name)
            have += bool(same)
            level = max(item.start, gem.level if gem else 0)
            detail = " · ".join(filter(None, (item.until, plain_text(item.entry).partition("\n")[0])))
            key = f"skill:{name}:{','.join(names)}"
            if not same:
                steps.append((level, Step(key, f"Consigue {name}", detail, [(s, note) for s, note, _ in supports], item.entry)))
                continue
            gems = max(same)[1]
            missing = [(f"Añade {s}", " · ".join(filter(None, (start > self.me.level and f"Desde el nivel {start}", note))))
                       for s, note, start in supports if s not in gems]
            surplus = [(f"Quita {g}", "") for g in gems if g not in names] if missing else []
            if missing:
                summary = f"{_count(len(missing), 'gema de asistencia', 'gemas de asistencia')} por añadir"
                steps.append((level, Step(key, f"Ajusta {name}", " · ".join(filter(None, (summary, detail))), missing + surplus, item.entry)))
        if not wanted:
            return steps, []
        self.progress.append(("Habilidades", have, len(wanted)))
        if self.me.passives and not self.me.skills:
            self.notes.append("El personaje importado no tiene gemas: todas las habilidades aparecen como pendientes.")
        extra = list(dict.fromkeys(n for n, _ in mine if n not in used))
        if not extra:
            return steps, []
        return steps, [Step(f"unused:{','.join(extra)}", "Retira las habilidades que la build no usa",
                            "El formato .build no admite metagemas: compruébalo antes de quitar una.", [(n, "") for n in extra])]

    # Equipo

    def _gear_steps(self):
        """[(nivel, paso, si es un arma)] de las piezas que no se sabe que estén conseguidas."""
        steps, have = [], 0
        wanted = _wanted(self.data.get("inventory_slots", []), self.me.level)
        for item in wanted:
            entry = item.entry
            place = entry["inventory_id"], entry.get("slot_x") or 0
            slot = SLOTS.get(place) or f"{place[0]}{f' ({place[1] + 1})' if place[1] else ''}"
            current = self.me.equipment.get(slot)
            unique, text = str(entry.get("unique_name") or "").strip(), plain_text(entry)
            names = {n.casefold() for n in (current.name, current.base) if n} if current else set()
            rows = [line.strip() for line in text.splitlines() if line.strip()]
            # Path of Building pone el nombre de la pieza en las primeras líneas.
            titled = current and current.rarity in ("Rare", "Unique") and current.name.casefold() in {r.casefold() for r in rows[:2]}
            if unique.casefold() in names if unique else titled:
                have += 1
                continue
            wearing = f"Llevas {current.name}" if current else "Hueco vacío"
            title = f"{slot}: {unique or (rows[0] if rows else 'pieza sin indicaciones')}"
            level = max(item.start, *(gear_level(name) for name in (unique, *rows[:2])))
            steps.append((level, Step(f"gear:{slot}:{item.start}:{unique or text}", title, " · ".join(filter(None, (wearing, item.until))),
                                           self._compare(rows if unique else rows[1:], current), entry), place[0].startswith(("Weapon", "Offhand"))))
        if wanted:
            self.progress.append(("Equipo", have, len(wanted)))
        return steps

    @staticmethod
    def _compare(rows, current):
        """Lo que pide la build y, si la pieza actual ya tiene ese modificador, su valor."""
        mine = {template(line): line for m in current.modifiers for line in m.lines} if current else {}
        found = []
        for row in rows:
            head, dot, rest = row.partition(". ")
            row = rest if dot and head.isdigit() else row  # listas numeradas
            line = mine.get(template(row))
            found.append((row, f"Ahora: {line}" if line else ""))
        return found


def plan_build(plan, data):
    """Contenido de un único .build con todas las fases, para seguirlas en el planificador del juego.

    El formato separa por nivel del personaje. Lo que se hace a un mismo nivel solo se distingue por la nota de su fase.
    """
    tree = load_tree()
    now = plan.level
    passives, steps, summary = [], {}, []

    def add(node, weapon_set, start, end, note):
        info = tree.nodes[node]
        if not info.id or weapon_set > 2 or end < start:  # el formato solo admite dos conjuntos de armas
            return
        entry = {"id": info.id}
        if weapon_set:
            entry["weapon_set"] = weapon_set
        if start > now or end < MAX_LEVEL:
            entry["level_interval"] = [start if start > now else 1, end]
        if text := "\n".join(filter(None, (authored.get((node, weapon_set)), note))):
            entry["additional_text"] = text
        passives.append(entry)

    authored = {}
    for entry in data.get("passives", []):
        if (node := tree.by_id.get(entry["id"])) is not None:
            authored[node, entry.get("weapon_set") or 0] = field_text(entry, "additional_text")
    taken = {node: (weapon_set, now, "") for node, weapon_set in plan.passives.items()}
    ascended = [(node, now, "") for node in plan.ascended]
    for number, phase in enumerate(plan.phases, 1):
        label = f"Fase {number}: {phase.title}"
        for move in phase.moves:
            for node in (*move.removed, *(n for n in move.added if n in taken)):
                if node in taken:
                    weapon_set, start, note = taken.pop(node)
                    # Lo que se devuelve ahora no se muestra; lo que se devuelve después, hasta ese nivel.
                    if move.level > now:
                        add(node, weapon_set, start, move.level - 1, note)
            taken.update({node: (weapon_set, move.level, label) for node, weapon_set in move.added.items()})
        returned = sum(len(m.removed) for m in phase.moves)
        level = phase.level
        for step in phase.steps:
            ascended += [(node, step.level or now, label) for node in step.ascending]
            if step.entry:
                steps[id(step.entry)] = step.level or now, label
        details = [not phase.title.startswith("Nivel") and f"nivel {level}", returned and f"devuelve {returned} pasivas", phase.gold and f"unos {_gold(phase.gold)} de oro"]
        details = ", ".join(filter(None, details))
        summary.append(f"{label} ({details})" if details else label)
    for node, (weapon_set, start, note) in taken.items():
        add(node, weapon_set, start, MAX_LEVEL, note)
    for node, start, note in ascended:
        add(node, 0, start, MAX_LEVEL, note)

    def noted(item):
        entry = dict(item.entry)
        level, label = steps.get(id(item.entry), (0, ""))
        if label:
            entry["additional_text"] = "\n".join(filter(None, (field_text(entry, "additional_text"), label)))
        if max(level, item.start) > now:
            entry["level_interval"] = [min(max(level, item.start), item.end), item.end]
        return entry

    result = {"name": f"{data['name']} · plan", "description": "\n".join(("Plan creado por PathCompanion.", *summary)),
              "passives": sorted(passives, key=lambda p: p["id"])}
    if plan.ascendancy:
        result["ascendancy"] = plan.ascendancy
    for key in ("skills", "inventory_slots"):
        result[key] = [noted(item) for item in _wanted(data.get(key, []), now)]
    return result
