"""Plan por fases para acercar el personaje a una build del planificador. Solo calcula: no lee ni escribe archivos."""
import re
from dataclasses import dataclass, field, replace

from pathcompanion.affixes import template
from pathcompanion.anoints import FIXED, PLACE, Anoint, all_anoints, asked as asked_anoints, cheap, named as find_anoint
from pathcompanion.attributes import ATTRIBUTES, Coming, GemStep, Outfit, State, gem_needs, put, support_needs, usable_level, wear
from pathcompanion.builds import entry_title, field_text, plain_text
from pathcompanion.craft import Recipe, craft
from pathcompanion.granted import asked_options, grants, needing
from pathcompanion.gems import meta_lines, read_metas
from pathcompanion.item import Item, Modifier
from pathcompanion.kept import Fit, View, place, worn_at
from pathcompanion.passives import MAX_LEVEL, Budget, Gem, Move, Route, all_gems, ascendancy_order, attribute_nodes, connected, find_gear, find_gem, gear_level, load_tree, path_to, plan_route, simpler_supports
from pathcompanion.preserve import losses, preserve
from pathcompanion.runes import Wanted, asked as asked_runes, cheaper, fitting, usual
from pathcompanion.links import FREE, ORBS, Rules, assign, file_level, main_gems, rank
from pathcompanion.sources import build_words, has_place, rarity, similar, tier, where
from pathcompanion.upgrades import (
    CAMPAIGN_END, ELEMENTS, MAX_RESISTANCE, add_up, character_resistances, choose_pieces, choose_runes, easy_tier, find_base, goal_at, item_lines, line_resistances, maximum_resistances, modifiers_met, needed_tier,
    penalty, sample_unique, search_for, settle, slot_base, milestones, stand_in, without_mark)

# Nivel orientativo para superar cada prueba, que da dos puntos de ascendencia. El juego exige nivel a la zona, no al personaje.
TRIAL_LEVELS = (22, 45, 65, 75)
PLAN_MARK = "Plan created by PathCompanion"  # así empieza la descripción del .build de un plan
PLAN_SUFFIX = " · plan"  # y así acaba su nombre
CHEAP_ANOINTS = 2  # las que se proponen hasta poner la de la build
MAX_STAGES = 8  # cambios de árbol que se siguen; más allá, solo los mayores
WORTH_CHANGING = 0.5  # parte de lo que falta de un atributo que tiene que dar el árbol para que compense cambiarlo antes o pagar por ello
SHORT_WAIT = 5  # niveles: si un atributo falta más adelante durante menos, se espera en vez de gastar oro
MAX_ATTRIBUTE_NODES = 8  # pasivas que se añaden a la build solo por su atributo; si no bastan, se pide en el equipo
# Cada web guarda los charms a su manera: Path of Building, tras los frascos; Mobalytics, en Charm1; Maxroll, en Trinket1 desde la 2.
SLOTS = {("Weapon1", 0): "Weapon 1", ("Offhand1", 0): "Weapon 2", ("Weapon2", 0): "Weapon 1 Swap", ("Offhand2", 0): "Weapon 2 Swap",
         ("Weapon3", 0): "Weapon 1 Set 3", ("Offhand3", 0): "Weapon 2 Set 3", ("Helm1", 0): "Helmet", ("BodyArmour1", 0): "Body Armour",
         ("Gloves1", 0): "Gloves", ("Boots1", 0): "Boots", ("Amulet1", 0): "Amulet", ("Belt1", 0): "Belt",
         ("Ring1", 0): "Ring 1", ("Ring2", 0): "Ring 2", ("Ring3", 0): "Ring 3",
         ("Flask1", 0): "Flask 1", ("Flask1", 1): "Flask 2", **{("Flask1", n + 1): f"Charm {n}" for n in range(1, 7)},
         **{("Charm1", n): f"Charm {n + 1}" for n in range(6)},
         **{("Trinket1", n + 1): f"Charm {n}" for n in range(1, 7)}}


@dataclass
class Step:
    key: str  # identifica el paso aunque se recalcule el plan
    title: str
    detail: str = ""
    lines: list[tuple[str, str]] = field(default_factory=list)
    entry: dict | None = None  # elemento de la build que consigue
    ascending: list[int] = field(default_factory=list)  # pasivas de ascendencia que asigna
    level: int = 0  # si hay que esperar a un nivel posterior al actual
    search: Item | None = None  # objeto de muestra para buscar parecidos en trade
    craft: Recipe | None = None  # cómo fabricarla
    until: int = 0  # en una pieza intermedia, último nivel antes de la definitiva
    slot: str = ""  # hueco, si es cambiar una pieza
    met: int = 0  # modificadores que pide y ya tiene la pieza que se lleva
    late: bool = False  # si es de los objetivos a largo plazo
    rank: int = 3  # tier de lo que consigue: cuanto menor, más tarde
    source: str = ""  # dónde se consigue
    instead: dict | None = None  # elemento de la build al que sustituyen mientras tanto las opciones que propone
    options: list[str] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)  # si se cumple por partes, la clave de cada línea: vale aunque el plan reparta las cosas de otra forma
    optional: bool = False  # ayuda mientras tanto, pero la build no lo pide
    when: list[int] = field(default_factory=list)  # desde qué nivel se puede hacer cada parte, si no esperan todas a «level»

    goal: str = ""  # notable a la que lleva un cambio del árbol
    costs: list[int] = field(default_factory=list)  # oro aproximado de cada parte o, si no las tiene, del paso
    moved: dict[int, int] = field(default_factory=dict)  # pasiva que cambia de conjunto de armas -> en cuál está: hay que devolverla y volver a cogerla
    reshape: int = 0  # oro aproximado de convertir en gema sin tallar cada una de las que quita y lo admiten; 0 si ninguna
    reshaped: list[str] = field(default_factory=list)  # las partes que quitan esas gemas
    safe: bool = True  # si, al cambiar el árbol, se puede seguir llevando lo que se lleva ahora sin esperar a otras piezas

    @property
    def first(self):
        """El nivel desde el que se puede empezar."""
        return min(self.when, default=self.level)


@dataclass
class Phase:
    title: str
    detail: str
    steps: list[Step]
    level: int
    passives: dict[int, int]  # árbol al terminar la fase
    moves: list[Move] = field(default_factory=list)
    gold: int = 0  # coste aproximado de lo que se devuelve o se cambia


@dataclass
class Target:
    """Lo que la build lleva en un hueco."""
    title: str
    unique: str  # nombre, si es un objeto único
    item_class: str  # "" si no se sabe
    wants: list[str]
    owned: bool  # si se lleva esa misma pieza, no otra que cumple lo que pide
    own: list[str] = field(default_factory=list)  # lo que pide sin contar las runas
    base: tuple | None = None  # (clase, base) si la build la dice
    match: float = 0.9  # qué parte de cada modificador basta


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
    choices: dict[int, str] = field(default_factory=dict)  # atributo que elegir en las pasivas nuevas que dan uno
    skills: list[str] = field(default_factory=list)  # gemas de habilidad de la build
    targets: dict[str, Target] = field(default_factory=dict)  # hueco -> pieza de la build
    staged: bool = False  # si la build cambia de árbol por el camino, se siga o no
    outfit: Outfit | None = None  # con el equipo que lleva ahora, para probar otras piezas en cada estado del árbol
    kept: list[Fit] = field(default_factory=list)  # dónde encaja cada objeto guardado
    owned: dict[str, str] = field(default_factory=dict)  # clave de cada pieza de la build ya conseguida -> su título
    sockets: dict[int, int] = field(default_factory=dict)  # id() de una gema de asistencia de la build -> nivel desde el que tiene hueco
    swaps: dict[int, str] = field(default_factory=dict)  # pasiva que ya tiene -> atributo por el que cambiar el suyo
    held: set[int] = field(default_factory=set)  # pasivas que la build no pide y que el plan conserva o añade para poder llevar el equipo


@dataclass
class Focus:
    """Por dónde va el personaje en el plan (progress.focus): lo que su .build enseña ahora."""
    phase: int  # la fase por la que va, desde 1
    done: set[str]  # claves de lo hecho: pasos enteros y partes
    postponed: set[str]  # lo mismo de lo pospuesto, también lo arrastrado
    spare: set[str]  # pasos que ya no hacen falta
    finished: set[int]  # fases terminadas
    tree: list[str] = field(default_factory=list)  # lo siguiente en el árbol (progress.next_tree): qué devolver y qué asignar
    now: list[str] = field(default_factory=list)  # los pasos que se pueden hacer ya
    ahead: list = field(default_factory=list)  # lo de los próximos niveles (progress.Overview.ahead)
    open: set[str] = field(default_factory=set)  # pasivas de otras fases que ya se pueden asignar: un punto libre no espera al resto


@dataclass
class _Mark:
    """El sitio en el plan de algo que se marca."""
    phase: int
    place: str
    key: str
    level: int


@dataclass
class _GearGoal:
    """Una pieza que pide la build, ya interpretada."""
    item: "_Wanted"
    slot: str
    title: str
    unique: str
    rows: list[str]
    asked: list[str]  # con las líneas de las runas señaladas
    wants: list[str]
    own: list[str]  # sin lo que dan las runas, que se ponen después
    stated: tuple | None  # (clase, base) si la build la dice
    base: tuple | None  # la misma o, si no, la de lo que se lleva
    named: bool  # se lleva esa misma pieza
    met: list[str]  # de «own», lo que ya da la que se lleva
    owned: bool  # la misma u otra que da todo lo que pide
    weapon: bool
    level: int  # desde el que se puede llevar o, si es difícil de conseguir, desde el que buscarla
    item_level: int
    late: bool = False  # difícil de conseguir: va al final del plan
    runes: list[Wanted] = field(default_factory=list)
    anoints: list[Anoint] = field(default_factory=list)  # las que pide en el amuleto


@dataclass
class _Wanted:
    entry: dict
    start: int
    end: int

    @property
    def until(self):
        return f"Until level {self.end}" if self.end < MAX_LEVEL else ""


@dataclass
class _GemUse:
    """Una gema de la build, entre los niveles en que se usa, para mirar los atributos que exige."""
    gem: Gem
    start: int
    end: int
    support: bool
    level: int | None = None  # el que tiene ahora la habilidad; None si aún no se tiene
    owner: str = ""  # la habilidad en la que va engarzada
    fixed: bool = False  # si es de linaje y mientras tanto la sustituye otra parecida


def wanted_entries(entries, level=0):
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
    return f"weapon set {weapon_set}" if weapon_set else "shared"


def _gold(amount):
    """Cantidad redondeada para leerla de un vistazo: 48,300."""
    step = 10 ** max(0, len(str(amount)) - 3)
    return f"{round(amount / step) * step:,}"


_recipes = {}


def _craft_once(*request):
    """La receta sin precios depende solo de la pieza: al rehacer el plan casi todas se repiten."""
    if request not in _recipes:
        if len(_recipes) > 500:
            _recipes.clear()
        item_class, base, lines, exact = request
        _recipes[request] = craft(item_class, base, list(lines), exact)
    return _recipes[request]


_VERBS = {"unused": "Remove", "swap": "Change", "runes-now": "Runes", "ascend-in": "Take", "ascend-out": "Refund", "ascend-clear": "Refund"}


def gold_left(step, done=frozenset()):
    """Oro aproximado de lo que queda por hacer de un paso."""
    return sum(cost for key, cost in zip(step.parts or [step.key], step.costs) if key not in done)


def gold_text(step, done=frozenset()):
    """Lo que cuesta en oro lo que queda de un paso, o "" si nada. Rehacer una gema es opcional y su precio, solo orientativo."""
    left, gems = gold_left(step, done), sum(key not in done for key in step.reshaped)
    return "\n".join(filter(None, (
        left and f"Costs about {_gold(left)} gold",
        gems and f"Optional: The Hooded One can reshape {'the removed gem into an uncut one' if gems == 1 else 'each removed gem into an uncut one'} "
                 f"for very roughly {_gold(step.reshape)} gold{'' if gems == 1 else ' each'}. It loses its quality and extra sockets")))


def orders(step, done=frozenset()):
    """[(verbo, lo que toca)] de lo que queda de un paso: qué devolver, asignar, quitar o añadir. Vacío si su título ya lo dice todo."""
    found = {}
    keys = step.parts if len(step.parts) == len(step.lines) else [""] * len(step.lines)
    for (title, detail), key in zip(step.lines, keys):
        verb, _, name = title.partition(" ")
        if key in done:
            continue
        if verb in ("Refund", "Take", "Remove", "Add"):
            found.setdefault(verb, []).append(name)
        elif step.key.startswith("skill:"):
            found.setdefault("With", []).append(title)
        elif kind := _VERBS.get(step.key.partition(":")[0]):
            found.setdefault(kind, []).append(f"{title} ({detail[0].lower()}{detail[1:]})" if kind == "Change" and detail else title)
    return [(verb, ", ".join(n if names.count(n) == 1 else f"{n} ×{names.count(n)}" for n in dict.fromkeys(names)))
            for verb, names in sorted(found.items(), key=lambda f: ("Refund", "Remove", "Take", "Add", "Change", "With", "Runes").index(f[0]))]


def gem_name(gem_id):
    gem = find_gem(gem_id)
    return gem.name if gem else entry_title({"id": gem_id})


def make_plan(character, data, size=10, quests=None, goal=0, lineage=CAMPAIGN_END, stand_ins=False, crafting=False, match=90, direct=False, kept=None,
              hard_uniques=2, options=0, runes=False, anoints=False, sockets=None, gem_level=20, early_tree=False, keep_stats=False):
    """character es un pob.Build con el equipo interpretado; data, el contenido de un .build; size, pasivas nuevas por fase;
    quests, los puntos de pasivas conseguidos en misiones, o None para suponerlas hechas; goal, las resistencias elementales que se
    arreglan antes que nada, o 0 para no mirarlas; lineage, el nivel desde el que buscar gemas de linaje; stand_ins, si se proponen
    piezas intermedias; match, qué parte (%) de cada modificador pedido basta para dar por conseguida una
    pieza rara; direct, si va al árbol final sin pasar por los de las etapas de la build; kept, los objetos guardados, {texto: Item};
    hard_uniques, cuántos tiers de únicos, desde el 0, se dejan para el final; options, cuántos únicos más fáciles se recomiendan
    mientras no se consigue el de la build; runes, si se incluyen las runas; anoints, si se incluye la unción del amuleto;
    sockets, los niveles desde los que se cuenta con cada hueco de gema de asistencia (links.Rules); gem_level, hasta qué nivel se
    cuenta con subir las gemas de habilidad; early_tree, si se comparan otros órdenes para que el árbol dé antes los atributos que
    hagan falta; keep_stats, si a lo que se busca o fabrica se le pide también lo que da la pieza que sustituye."""
    def attempt(swaps=None, early=0):
        planner = _Planner(character, data, size, quests, goal, lineage, stand_ins, crafting, match, direct, kept, hard_uniques, options, runes, anoints,
                           sockets, gem_level, swaps, early, keep_stats)
        return planner, planner.plan()

    planner, plan = attempt()
    if not early_tree:
        return plan
    # Primero lo que el árbol ya va a dar por sí solo; después, qué atributos cambiar en las pasivas que se quedan.
    if early := planner.helpful_state()[0]:
        planner, plan = attempt(None, early)
    if swaps := planner.useful_swaps():
        other = attempt(swaps, early)
        if early != (again := other[0].helpful_state()[0]):  # con otros atributos, la ruta puede ser distinta
            other = attempt(swaps, again)
        if other[0].shortfall() < planner.shortfall():
            plan = other[1]
    return plan


class _Planner:
    def __init__(self, character, data, size, quests, goal, lineage, stand_ins, crafting=False, match=90, direct=False, kept=None,
                 hard_uniques=2, options=0, runes=False, anoints=False, sockets=None, gem_level=20, swaps=None, early=0, keep_stats=False):
        self.swaps = swaps or {}  # {pasiva que ya tiene: atributo por el que cambiarlo antes que nada}
        self.early = early  # estado del árbol al que se llega antes de conseguir gemas y armas; 0 si van antes ellas
        self.worn_resists = None  # (personaje, sus resistencias)
        self.keep_stats, self.seeking = keep_stats, []  # seeking: [(paso, atributos que hay que buscar en una pieza cualquiera, sus líneas)]
        self.kept_passives, self.final_tree, self.moments = {}, {}, []
        self.tree_moves, self.trial_first = [], False
        self.rules, self.sockets = sockets or Rules(), {}
        self.gem_level, self.gem_uses, self.for_gems = gem_level, [], set()  # for_gems: pasivas cuyo atributo se elige por las gemas
        self.anoints, self.words = anoints, {}
        self.amulet_anoints = {a.node for e in data.get("inventory_slots", []) if e.get("inventory_id") == "Amulet1"
                               for a in asked_anoints(map(unnumbered, plain_text(e).splitlines()))}
        self.off_tree = []  # las que la build final lleva en su lista de pasivas, sin poder llegar a ellas
        self.hard_uniques, self.options, self.runes = hard_uniques, options, runes
        self.resist_runes = {}  # hueco -> huecos de runa libres que ya ocupan las de resistencias
        self.kept, self.fits, self.start = kept or {}, [], character
        self.match = match / 100
        self.direct, self.staged = direct, False
        self.goal, self.lineage, self.stand_ins, self.crafting = goal, lineage, stand_ins, crafting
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
        self.targets = {}
        self.metas = read_metas(data)
        self.option_goals, self.option_clash = asked_options(
            wanted_entries([*data.get("skills", []), *self.metas], character.level), self.wanted_ascendancy, character.level,
            {n: c for n, c in character.choices.items() if n in character.passives})
        self.returned_ascendancy = set()
        self.kept_final = set()
        self.passing, self.gem_help = [], []  # como en Outfit

    def plan(self):
        current, current_ascendancy = self._split(self.me.passives)
        *earlier, (_, final, starts) = self._stages()
        target, target_ascendancy = self._split(final, True)
        self.final_passives = final
        stages = [*((until, self._split(passives)[0], begin) for until, passives, begin in earlier), (MAX_LEVEL, target, starts)]
        if not self.me.passives and target:
            self.notes.append("The character's passives are unknown, so the plan starts from scratch. Import it again from Path of Building.")
        self._check_class(target_ascendancy)
        ascending = self._ascendancy_steps(current_ascendancy, target_ascendancy)
        # Los puntos y conjuntos de armas que da la ascendencia son los de la que se va a tener.
        keeps = not self.same_class or not target_ascendancy and self.ascendancy == self.wanted_ascendancy
        moves, start_tree = self._route(current, stages, current_ascendancy, current_ascendancy if keeps else target_ascendancy, ascending)

        self.words = build_words([w.entry["id"] for w in wanted_entries(self.data.get("skills", []), self.me.level)], target)
        self.final_tree = target
        self._expect_gear()
        self.gear_done = sum(g.owned for g in self.wanted_gear)
        kept_now, kept_later = self._keep()
        self.resists = character_resistances(self.me, self.quests) if self.goal and self.me.equipment else None
        skills, rare_gems, unused = self._skill_steps()
        # Las resistencias van antes que el resto del equipo, también al comprobar que todo se pueda llevar.
        resists, resist_detail = self._resist_steps()
        gear = self._gear_steps()
        runes_now, runes_later, runes_late = self._rune_steps()
        anoints, anoints_late = self._anoint_steps(current)
        skills = self._option_steps() + self._gem_attribute_steps() + skills
        weapons = [(level, step) for level, step, weapon in gear if weapon]
        others = kept_later + [(level, step) for level, step, weapon in gear if not weapon and not step.late] + runes_later + anoints
        now = self.me.level
        # Lo más raro, lo último; con lo mismo, cada pieza antes que sus runas.
        long_term = sorted([*(step for _, step, _ in gear if step.late), *rare_gems, *runes_late, *anoints_late], key=lambda s: -s.rank)

        def ready(steps):
            return [step for level, step in steps if level <= now]

        respec, later = [m for m in moves if m.level <= now], [m for m in moves if m.level > now]
        title, detail = self._ascendancy_title()
        # Primero, poder llevarlo todo; después lo que más protege y menos cuesta; lo más difícil, al final.
        self.tree_moves = chunks = self._chunks(respec)
        # Cambiar de ascendencia exige una prueba, que se hace mejor ya equipado.
        self.trial_first = any(step.key.startswith("trial:") for step in ready(ascending))
        ascend = Phase(title, detail, ready(ascending), now, start_tree)

        def tree_phases(first, last):
            return [self._tree_phase(f"Reassign passives{f' ({n} of {len(chunks)})' if len(chunks) > 1 else ''}", chunk,
                                     self._early_reason() if n == 1 and self.early else "At your current level.")
                    for n, chunk in enumerate(chunks, 1) if first <= n <= last]

        before = next((n for n, chunk in enumerate(chunks, 1) if self.early and chunk[-1].taken is self.outfit.states[self.early].passives), 0)
        early = [ascend, *tree_phases(1, before)] if before else []
        phases = [Phase("Change attribute passives", "Do this first: it is cheaper than a refund and saves looking for these attributes on gear.",
                        self._swap_steps(), now, start_tree),
                  *early,
                  Phase("Wear all your gear", "Everything after this counts on it.", self._shortage_steps(), now, start_tree),
                  Phase("Equip what you kept", "You can wear them now. Everything after this counts on them.", kept_now, now, start_tree),
                  Phase("Elemental resistances", resist_detail, ready(resists), now, start_tree),
                  Phase("Runes", "Cheap ones for now. A rune is lost when you replace it, so keep the best ones for your final gear.", runes_now, now, start_tree),
                  Phase("Skills and weapons", "Get these before touching the tree." if not before else
                        "Get these before going on with the tree." if before < len(chunks) else "With your new passives in place.",
                        ready(skills) + ready(weapons), now, start_tree),
                  *([] if before else [ascend]), *tree_phases(before + 1, len(chunks))]
        if before:
            for phase in phases[len(early) + 1:]:
                if not phase.moves:
                    phase.passives = early[-1].passives
        tree_now = respec[-1].taken if respec else start_tree
        phases.append(Phase("Rest of the gear", "Easiest first. Swap each piece when you have a better one.", ready(others), now, tree_now))
        growth = self._growth(later)
        self._add_later(growth, [s for s in (*resists, *skills, *weapons, *ascending, *others) if s[0] > now], tree_now)
        phases += growth
        last = phases[-1]
        phases.append(Phase("Long-term goals", "Hard to get and usually expensive: leave these until everything else is in place. The rarest come last.", long_term,
                            max(last.level, self.lineage), last.passives))
        last = phases[-1] if long_term else last
        phases.append(Phase("Finishing touches", "", unused, last.level, last.passives))
        for phase in phases:
            phase.gold = sum(gold_left(step) for step in phase.steps)
            if phase.gold:
                place = self._levels(phase.moves[0].level, phase.level).lower() if phase.moves else f"level {now}"
                phase.detail = f"{phase.detail} {'Refunds' if phase.moves or phase is ascend else 'It will'} cost about {_gold(phase.gold)} gold ({place}).".strip()
        if total := sum(p.gold for p in phases):
            self.notes.append(f"Refunding and changing passives will cost about {_gold(total)} gold in total. The price of each one rises with level, "
                              f"and each ascendancy point costs {self.tree.ascendancy_factor} times as much.")
        ascendancy = self.wanted_ascendancy if self.same_class and self.wanted_ascendancy else self.ascendancy
        kept = sorted(current_ascendancy - self.returned_ascendancy)
        choices = {n: a for n, a in self.outfit.choices.items() if n not in self.me.attributes or n in self.swaps}
        self.moments = self._moments()
        # Lo que ya cumple un objetivo de más adelante vuelve a hacer falta si se cambia por otra pieza.
        self.me = self.start  # para probar otras piezas cuenta lo que lleva, no lo que ha guardado
        self.wanted_gear, placed = self._read_gear(), {c.key for c in self.placed}
        worn_gear = [Coming(self._gear_key(g), g.slot, self._worn(g.slot, self.me.equipment[g.slot]), self._first_state(g.level, g.weapon), False)
                     for g in self.wanted_gear if g.owned and not g.named and g.level > now and self._gear_key(g) not in placed]
        waiting = [f for f in self.fits if self._before_final(f)]
        levels = {self._gear_key(g): MAX_LEVEL if g.late else g.level for g in self.wanted_gear} | {f.key: f.level for f in waiting}
        coming = sorted([f.coming for f in waiting] + self.placed + worn_gear, key=lambda c: (not c.soon, not c.soon and levels[c.key]))
        starts = {self._gear_key(g): g.level for g in self.wanted_gear}
        coming = [replace(c, level=max(c.level, starts.get(c.key, 0))) for c in coming]
        outfit = self._outfit(self.outfit.states)
        outfit.choices, outfit.bonus, outfit.coming = dict(self.outfit.choices), self.outfit.bonus, coming
        outfit.passing = self.passing + [f.coming for f in self.fits if f.placed and f not in waiting]
        outfit.gem_help = self.gem_help
        if self.keep_stats:
            self._choose_replaced(outfit)
        phases, seen = [p for p in phases if p.steps], {}
        for step in (s for p in phases for s in p.steps):
            for i, part in enumerate(step.parts):  # una pasiva puede volver a hacer falta en otra etapa: cada vez se marca aparte
                seen[part] = seen.get(part, 0) + 1
                if seen[part] > 1:
                    step.parts[i] = f"{part}#{seen[part]}"
        outfit.gem_steps = self._gem_demands(phases)
        outfit.pieces, outfit.moments = self._pieces(), self._demands(phases)
        return Plan(phases, self.notes, self.progress, start_tree, self.warning, now, ascendancy, kept, choices,
                    [w.entry["id"] for w in wanted_entries(self.data.get("skills", []), now)], self.targets, self.staged, outfit, self.fits,
                    {self._gear_key(g): g.title for g in self.wanted_gear if g.owned}, self.sockets, dict(self.swaps), set(self.kept_passives) - set(target))

    def _respec_price(self, level):
        return self.tree.respec[level - 1]

    def _ascendancy_price(self, node, level):
        return self.tree.ascendancy_factor * self._cost([node]) * self._respec_price(level)

    def _reshaping(self, names, parts, level):
        """Los campos de Step con lo que costaría rehacer las gemas que se quitan. Las de linaje no salen de una sin tallar.

        GGG no publica el precio: solo dijo que se parecería al de devolver una pasiva a tu nivel.
        """
        lineage = {gem.name for s in self.me.skills for g in (s.gem, *s.supports) if (gem := find_gem(g)) and gem.kind == "l"}
        found = [part for name, part in zip(names, parts) if name not in lineage]
        return {"reshape": self._respec_price(max(level, self.me.level)), "reshaped": found} if found else {}

    # Pasivas

    def _stages(self):
        """[(último nivel, {pasiva: conjunto}, {pasiva: nivel desde el que la pide})] desde el nivel actual. La última es la build final."""
        wanted, unknown = wanted_entries(self.data.get("passives", [])), []
        end = max((w.end for w in wanted), default=MAX_LEVEL)
        known = []
        for item in sorted(wanted, key=lambda w: w.end):
            node = self.tree.by_id.get(item.entry["id"])
            if node is None:
                unknown.append(item.entry["id"])
                continue
            weapon_set = item.entry.get("weapon_set")
            known.append((item, node, weapon_set if weapon_set in (1, 2, 3) else 0))  # PoB también escribe el tercero
        unknown = list(dict.fromkeys(unknown))
        if unknown:
            self.notes.append(f"{_count(len(unknown), 'passive', 'passives')} not recognised, left out of the plan: "
                              f"{', '.join(unknown[:5])}{'…' if len(unknown) > 5 else ''}")
        ends = [item.end for item, _, _ in known if self.me.level <= item.end < end]
        self.staged = bool(ends)
        changes = [] if self.direct else sorted(sorted(set(ends), key=lambda e: (-ends.count(e), e))[:MAX_STAGES])
        found = []
        for until in (*changes, end):
            taken, starts = {}, {}
            for item, node, weapon_set in known:
                if item.start <= until <= item.end and (until < end or item.end == end):
                    taken[node] = weapon_set if taken.get(node, weapon_set) == weapon_set else 0
                    starts[node] = item.start
                    self.texts[node] = plain_text(item.entry)
            found.append((until, taken, starts))
        return found

    def _split(self, passives, final=False):
        """(árbol común, ascendencia), sin lo que no cuesta puntos ni se asigna: inicios, premios de misiones y unciones."""
        main, ascendancy, anointed = {}, set(), []
        for node, weapon_set in passives.items():
            info = self.tree.nodes.get(node)
            if not info or "s" in info.flags:
                continue
            if info.ascendancy:
                ascendancy.add(node)
            elif not info.near and "f" not in info.flags or node in self.amulet_anoints and not info.near & passives.keys():
                anointed.append(node)
            elif "f" not in info.flags:
                main[node] = weapon_set
        if final:
            self.off_tree = [all_anoints()[n] for n in anointed if n in all_anoints()]
            for node in anointed:
                if self.anoints and node in all_anoints():
                    continue  # tiene su paso
                if node not in self.me.passives:
                    self.notes.append(f"{self.tree.nodes[node].name} is not on the tree: you get it by anointing the amulet.")
        return main, ascendancy

    def _line(self, node, weapon_set=0):
        goal = self.option_goals.get(node) if node not in self.me.passives else None
        name, stats = self.tree.text(node, goal[0].choice if goal else self.me.choices.get(node), self.ascendancy, self.me.class_name)
        if goal:
            name = f"{self.tree.nodes[node].name}: choose {name}"
        where = f"Weapon set {weapon_set}" if weapon_set else ""
        if "a" in self.tree.nodes[node].flags and node not in self.me.passives:
            chosen = self.outfit.choices.get(node)
            stats = f"Choose {chosen}: your {'gems need' if node in self.for_gems else 'gear needs'} it" if chosen else f"{stats}: choose the one you like"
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
            self.warning = "Your character's class is not recognised: the plan leaves out passives and ascendancy."
            self.same_class = False
        elif not self.wanted_ascendancy:
            self.warning = f"The build does not state its class. Check that it is for {mine} before following the plan."
        elif (wanted := self.tree.ascendancies[self.wanted_ascendancy][1]) != mine:
            self.warning = (f"This build is for {wanted} and your character is {mine}. Class cannot be changed: "
                            "the plan only gets closer to its tree, without the ascendancy. To follow it fully you need another character.")
            self.same_class = False

    def _ascendancy_title(self):
        name, new = (self.tree.ascendancies.get(i, ("", ""))[0] for i in (self.ascendancy, self.wanted_ascendancy))
        if not new or self.ascendancy == self.wanted_ascendancy:
            return "Ascendancy", ""
        return ("Change ascendancy", f"From {name} to {new}.") if name else ("Choose your ascendancy", f"The build uses {new}.")

    def _ascendancy_steps(self, current, target):
        new = self.wanted_ascendancy
        if not self.same_class or not new:
            return []
        name = self.tree.ascendancies[new][0]
        target = {n for n in target if self.tree.nodes[n].ascendancy == new}
        if target:
            self.progress.append(("Ascendancy", self._cost(current & target), self._cost(target)))
        points, now = self._cost(current), self.me.level
        first = max(now, TRIAL_LEVELS[0])
        steps = []  # (nivel, paso)
        if new != self.ascendancy:
            self.returned_ascendancy = set(current)
            if self.ascendancy:
                steps.append((now, Step(
                    f"trial:{new}", "Complete an ascendancy trial",
                    "Preferably of the same tier as the last one that gave you points: a lower one may not offer the change.")))
                if current:
                    steps.append((now, Step(
                        f"ascend-clear:{sorted(current)}", f"Refund {_count(points, 'point', 'points')} of {self.me.ascendancy}",
                        "All of them. Do it after the trial, with the NPC next to the altar, so you do not run it without your bonuses.",
                        [self._line(n) for n in sorted(current)], parts=[f"give:{n}:0" for n in sorted(current)],
                        costs=[self._ascendancy_price(n, now) for n in sorted(current)])))
                steps.append((now, Step(f"ascend:{new}", f"Choose {name} at the altar",
                                        "“Change” appears once no points are allocated. You keep the points you earned.")))
            else:
                steps += [(first, Step(f"trial:{new}", "Complete your first ascendancy trial")),
                          (first, Step(f"ascend:{new}", f"Choose {name} at the altar"))]
        elif target and (surplus := sorted(current - target)):
            self.returned_ascendancy = set(surplus)
            steps.append((now, Step(f"ascend-out:{surplus}", f"Refund {_count(self._cost(surplus), 'ascendancy point', 'ascendancy points')}", "",
                                    [self._line(n) for n in surplus], parts=[f"give:{n}:0" for n in surplus],
                                    costs=[self._ascendancy_price(n, now) for n in surplus])))
        if target - current:
            groups, spent = {}, self._cost(current & target)
            for node in ascendancy_order(self.tree, self.tree.starts[new], current & target, target):
                spent += self._cost([node])
                # Los que ya tiene, ahora; los demás, de dos en dos con cada prueba.
                trial = 0 if spent <= points else min((spent + 1) // 2, len(TRIAL_LEVELS))
                groups.setdefault(trial, []).append(node)
            for trial, nodes in groups.items():
                detail = f"From trial {trial}, usually completed around level {TRIAL_LEVELS[trial - 1]}." if trial else ""
                cost = self._cost(nodes)
                steps.append((max(now, TRIAL_LEVELS[trial - 1]) if trial else now, Step(
                    f"ascend-in:{nodes}", f"Allocate {_count(cost, 'point', 'points')} of {name}" if cost else f"Choose the {name} options", detail,
                    [self._line(n) for n in nodes], ascending=nodes, parts=[f"take:{n}:0" for n in nodes])))
        return steps

    def _route(self, current, stages, before, unlocked, ascending):
        """(pasos por el árbol, árbol de partida). «stages» es [(último nivel, pasivas, desde qué nivel pide cada una)]; la última, la build final."""
        target = stages[-1][1]
        start = self.tree.starts.get(self.me.class_name)
        original = State(self.me.level, current, frozenset(before))
        if start is None or not target:
            self.outfit = self._outfit([original])
            return [], current
        now = self.me.level
        nodes = [self.tree.nodes[n] for n in unlocked]
        budget = Budget(self.quests, sum(n.points for n in nodes), sum(n.special for n in nodes), 3 if any("w" in n.flags for n in nodes) else 2)
        if lost := {n: s for n, s in current.items() if s > budget.sets}:
            # Al dejar la ascendencia que da el tercer conjunto, sus pasivas también se pierden.
            current = {n: s for n, s in current.items() if n not in lost}
            ascending.insert(min(1, len(ascending)), (now, Step(
                f"out:{sorted(lost)}", f"Refund {len(lost)} {_pool(3)} {'passive' if len(lost) == 1 else 'passives'}", "That set only exists with the ascendancy points you are about to change.",
                [self._line(n, s) for n, s in lost.items()], parts=[f"give:{n}:{s}" for n, s in lost.items()],
                costs=[self._respec_price(now)] * len(lost))))
        if over := sum(s > budget.sets for s in target.values()):
            self.notes.append(f"The build has {_count(over, 'passive', 'passives')} in a third weapon set, which its ascendancy does not give.")
        gained = {n: level for level, step in ascending for n in step.ascending}

        def states(route):
            found = [original]
            for level, taken in ((now, current), *((m.level, m.taken) for m in route.moves)):
                found.append(State(level, taken, frozenset(n for n in unlocked if n in before or gained.get(n, now) <= level)))
            return found

        def make(kept):
            """Una ruta por etapa, cada una desde donde acaba la anterior. «kept» es {pasiva: (conjunto, etapa desde la que se necesita)}."""
            whole, level, taken = Route([], {}, {}, {}), now, current
            for number, (until, wanted, starts) in enumerate(stages):
                extra = {n: s for n, (s, since) in kept.items() if since <= number}
                order = {n: begin if begin > now else 0 for n, begin in starts.items()} | dict.fromkeys(extra, -1)
                route = plan_route(self.tree, start, level, taken, wanted | extra, order, unlocked, budget, until, not number)
                for move in route.moves:
                    move.stage = number
                whole = Route(whole.moves + route.moves, whole.links | route.links, route.left, route.spare)
                level, taken = until + 1, route.moves[-1].taken if route.moves else taken
            return whole

        route, kept = self._wearable_route(make, states, current, [wanted for _, wanted, _ in stages])
        self.kept_passives = kept
        if len(stages) > 1:
            changes = [str(until + 1) for until, _, _ in stages[:-1]]
            self.notes.append(f"Follows the levelling stages of the build: its tree changes at level {_listed_text(changes)}. "
                              "To save the refunds and go straight to the final tree, change it in “Options”.")
            first = stages[0][1]
            self.progress.insert(0, ("Passives of this stage", sum(current.get(n) == s for n, s in first.items()), len(first)))
        elif self.staged and self.direct:
            self.notes.append("Goes straight to the final tree, without the ones of the earlier stages. You can change it in “Options”.")
        self._outside_help(ascending, now)
        numbers = sorted({0, *target.values()})
        self.progress[:0] = [
            ("Passives" if len(numbers) == 1 else f"{_pool(number).capitalize()} passives",
             sum(current.get(n) == s for n, s in target.items() if s == number), sum(s == number for s in target.values()))
            for number in numbers if number in target.values()]
        free = {n: points for n, points in budget.free(current, now).items() if points}
        if free and current:
            parts = [f"{points} for {_pool(n)}" if n else f"{points} for any passive" for n, points in free.items()]
            self.notes.append(f"Unspent passive points the plan counts on: {', '.join(parts)}." + (
                " This assumes quests are done: if not, change it in “Options”." if self.quests is None else ""))
        if route.links:
            self.notes.append(f"Adds {_count(len(route.links), 'connecting passive', 'connecting passives')} that the build does not include.")
        if held := [n for n in kept if n in current]:
            names = ", ".join(dict.fromkeys(self._line(n)[0] for n in held))
            self.notes.append(f"You keep {_count(len(held), 'passive', 'passives')} only to be able to wear your current gear: {names}. "
                              "Open the plan again once you change that gear.")
        if extra := len(kept) - len(held):
            self.notes.append(f"Adds {_count(extra, 'attribute passive', 'attribute passives')} so that you can keep wearing your gear.")
        route.left = {n: s for n, s in route.left.items() if n in target}
        if route.left:
            self.notes.append(f"{_count(len(route.left), 'passive of the build is', 'passives of the build are')} left out: "
                              "they do not fit in the shared or weapon set points at level 100, or cannot be reached."
                              + (" Some make room for the passives your current gear needs." if kept else ""))
        if route.spare:
            self.notes.append(f"You keep {_count(len(route.spare), 'passive', 'passives')} the build does not use, because you have points to spare.")
        return route.moves, current

    # Equipo que se puede llevar

    def _worn(self, slot, item):
        found = slot_base(slot, item) or ("", "")
        return wear(item.name, *found, item_lines(item))

    def _expect_gear(self):
        """Lee las piezas de la build y las tiene en cuenta desde el principio, para no perder por el camino los atributos que van a pedir."""
        self.wanted_gear = self._read_gear()
        self.outfit.coming = [
            Coming(self._gear_key(g), g.slot, wear(g.title, *(g.base or ("", "")), g.wants), self._first_state(g.level, g.weapon, g.late),
                   g.level <= self.me.level and not g.late)
            for g in self.wanted_gear if not g.owned and not g.slot.startswith(("Flask", "Charm"))]
        for goal in self.wanted_gear:
            self.targets.setdefault(goal.slot, Target(goal.unique or (goal.rows[0] if goal.rows else ""), goal.unique, goal.stated[0] if goal.stated else "",
                                                      add_up(goal.wants), goal.named, goal.own, goal.stated, self.match))

    def _goal_for(self, slot):
        return next((g for g in self.wanted_gear if g.slot == slot), None)

    def _before_final(self, fit):
        """Si se lo pone antes de poder llevar la pieza de la build. Si no, solo sirve mientras no la consiga."""
        goal = self._goal_for(fit.slot)
        return fit.placed and (fit.final or fit.index == 0 or not goal or goal.late or goal.level > fit.level)

    def _keep(self):
        """([paso], [(nivel, paso)]) con los objetos guardados que encajan. Desde aquí el plan cuenta con los que ya puede llevar."""
        if not self.kept:
            return [], []
        skills = [w.entry["id"] for w in wanted_entries(self.data.get("skills", []), self.me.level)]
        self.fits = place(self.kept, self.me, View(self.targets, self.outfit, skills), self.goal, self.quests)
        placed = [f for f in self.fits if f.placed]
        if not placed:
            return [], []
        for index in range(len(self.outfit.states)):
            self.outfit.choose(worn_at(self.outfit.worn, placed, index), index, index)
        now = [f for f in placed if not f.index and f.level <= self.me.level]
        steps = {id(f): self._kept_step(f) for f in placed}
        self.outfit.worn = worn_at(self.outfit.worn, now, 0)
        if now:  # sin lo que haya que quitarse para empuñar un arma nueva
            equipment = self.me.equipment | {f.slot: f.item for f in now}
            self.me = replace(self.me, equipment={slot: item for slot, item in equipment.items() if slot in self.outfit.worn})
        self._expect_gear()
        # Las que son de la build ocupan el lugar de su paso.
        self.kept_final = {f.slot for f in placed if f.final}
        replaced = {self._gear_key(self._goal_for(slot)) for slot in self.kept_final}
        self.outfit.coming = [f.coming for f in placed if f not in now and self._before_final(f)] + [
            c for c in self.outfit.coming if c.key not in replaced]
        return [steps[id(f)] for f in now], [(f.level, steps[id(f)]) for f in placed if f not in now]

    def _kept_step(self, fit):
        goal = self._goal_for(fit.slot)
        detail = " · ".join(filter(None, (f"Replaces {fit.replaces}" if fit.replaces else "Empty slot", fit.until and f"Until you get {fit.until}",
                                          fit.final and ("The piece your build uses" if fit.named else "Has everything your build asks for"), fit.index and fit.level <= self.me.level and "After reassigning passives")))
        step = Step(fit.key, f"{fit.slot}: equip {fit.item.name or fit.item.base}", detail, fit.lines, slot=fit.slot)
        if fit.final:
            step.entry = goal.item.entry
        elif place_id := next((k for k, slot in SLOTS.items() if slot == fit.slot and "3" not in k[0]), None):
            step.entry = {"inventory_id": place_id[0]} | ({"slot_x": place_id[1]} if place_id[1] else {})
            if fit.item.rarity == "Unique":
                step.entry["unique_name"] = fit.item.name
            step.until = goal.level - 1 if goal else MAX_LEVEL
        return step

    def _outfit(self, states):
        worn = {slot: self._worn(slot, item) for slot, item in self.me.equipment.items()}
        # Las gemas que la build no usa se retiran: no obligan a nada.
        wanted = {gem_name(e["id"]) for e in self.data.get("skills", [])}
        wanted |= {gem_name(e["id"]) for meta in self.metas for e in (meta, *meta.get("support_skills", []))} if wanted else set()
        skills = [s for s, own in zip(needing(self.me), self.me.skills) if not wanted or gem_name(own.gem) in wanted]
        return Outfit(self.me.class_name, self.ascendancy, states, self.me.attributes, worn, skills, self.me.choices, self.swaps)

    def _wearable_route(self, make, states, current, targets):
        """(ruta, pasivas añadidas para no dejar de poder llevar nada). Lo que el árbol no puede resolver queda en outfit.bonus.

        «targets» son los árboles de cada etapa.
        """
        kept, self.asked = {}, set().union(*targets)
        last = 6 + len(targets)
        for attempt in range(last + 1):
            route = make(kept)
            outfit = self._outfit(states(route))
            more, fixed = {}, set(self.me.passives)
            self.asked |= set(route.links)
            while problem := outfit.settle(fixed):
                index, number, attribute, amount = problem
                if index > 1 and attempt < last:  # antes solo ha cambiado la ascendencia
                    stage = route.moves[index - 2].stage
                    held = {n: s for n, (s, since) in (kept | more).items() if since <= stage}
                    found = self._providers(outfit, problem, current, {**route.links, **targets[stage], **held})
                    # Las que ya tiene se conservan desde el principio; las nuevas, solo desde que hacen falta.
                    more |= {n: (s, 0 if n in current else stage) for n, s in found.items()}
                if attribute == "grip":
                    outfit.ignore_grip(number)
                else:
                    outfit.bonus.append((index, attribute, amount))
            if not more:
                break
            kept |= more
        self.outfit = outfit
        return route, kept

    def _providers(self, outfit, problem, current, goal):
        """Pasivas que conservar o añadir para tener un atributo: primero las que ya tiene y pensaba devolver."""
        index, number, attribute, amount = problem
        found = {}
        # Una que se va a conservar puede devolverse un tiempo si las que la sostienen sobran: se conservan también estas.
        allowed = {n: s for n, s in current.items() if s in (0, number)}
        there = outfit.states[index].passives
        for node in allowed:
            if goal.get(node) == current[node] and node not in there and (outfit.grips(node) if attribute == "grip" else outfit.gives(node, attribute) >= 5):
                found |= {n: current[n] for n in path_to(self.tree, self.tree.starts[self.me.class_name], allowed, node) if goal.get(n) != current[n]}
        if found:
            return found
        options = [n for n in allowed if n not in goal]
        if attribute == "grip":
            return {n: current[n] for n in options if outfit.grips(n)}
        near = connected(self.tree, self.tree.starts[self.me.class_name], current)
        place = {n: i for i, n in enumerate(near)}
        for node in sorted(options, key=lambda n: (-outfit.gives(n, attribute), place.get(n, 0))):
            given = outfit.gives(node, attribute)
            if amount <= 0 or given < 5:
                break
            found[node] = current[node]
            amount -= given
        added = sum(n not in current for n in goal if n not in self.asked)
        if amount > 0 and added < MAX_ATTRIBUTE_NODES:
            found |= dict.fromkeys(attribute_nodes(self.tree, {**goal, **found}, min(-(-int(amount) // 5), MAX_ATTRIBUTE_NODES - added)), 0)
        return found

    def _outside_help(self, ascending, now):
        """Pasos para conseguir fuera del árbol los atributos que un cambio va a quitar. Los de más adelante van en su fase."""
        self.help = {}
        for index, attribute, amount in self.outfit.bonus:
            self.help.setdefault(index, {}).setdefault(attribute, 0)
            self.help[index][attribute] += amount
        if early := self.help.pop(1, None):
            ascending.insert(0, (min((level for level, _ in ascending), default=now), self._attribute_step(early)))

    def _shortage_steps(self):
        """Lo que ya no puede usar con lo que lleva. El resto del plan no se lo exige, porque la app puede no interpretar algún efecto."""
        lacking, names = self.outfit.shortage(self.early) if self.me.passives else ({}, [])
        if not lacking:
            return []
        step = self._attribute_step(lacking)
        step.key = f"shortage:{step.title}"
        step.title = f"Get {_listed(lacking)} to use what you wear"
        step.detail = f"Needed for {', '.join(names)}. If the game does not show it in red, tick this step: some effects are not counted"
        return [step]

    def _attribute_step(self, lacking):
        text = _listed(lacking)
        reaches = [r for a, amount in lacking.items() if (r := easy_tier("Rings", "Iron Ring", f"+1 to {a}", self.me.level, amount))]
        lines = [(r.text, f"On a ring or amulet. {r.detail}") for r in reaches]
        step = Step(f"attributes:{text}", f"First get {text}", "Do this before anything else in this phase, or you would not be able to wear all your gear",
                    lines, search=search_for("Rings", "Iron Ring", [r.text for r in reaches]) if reaches else None)
        self.seeking.append((step, {a: n for a, n in lacking.items() if a != "grip"}, lines))
        return step

    # Lo que no se debe perder al cambiar una pieza

    def _need(self, slot, level):
        """{resistencia: puntos que faltan para lo que conviene tener a ese nivel, en negativo si sobran}. Sigue la curva de goal_at hasta la
        máxima, contada sin la pieza del hueco, aunque el plan busque menos. None en los otros conjuntos de armas, que no se cuentan."""
        if slot.endswith(("Swap", "Set 3")):
            return None
        if not self.worn_resists or self.worn_resists[0] is not self.me:
            self.worn_resists = self.me, character_resistances(self.me, self.quests)
        worn, grows = self.worn_resists[1], penalty(level) - penalty(self.me.level)
        given = maximum_resistances(item_lines(self.me.equipment.get(slot)))
        return {name: goal_at(MAX_RESISTANCE, level, cap - given[name] + MAX_RESISTANCE) + (0 if name == "Chaos" else grows) - worn.values[name]
                for name, cap in worn.caps.items()}

    def _preserve(self, slot, item_class, base, lines, level, need=None, extra=None, given=()):
        level = max(level, self.me.level)
        return preserve(self.me, slot, item_class, base, lines, level, need or self._need(slot, level), self._skill_ids(), extra, given)

    def _skill_ids(self):
        return [w.entry["id"] for w in wanted_entries(self.data.get("skills", []), self.me.level)]

    @staticmethod
    def _kept_rows(rows, kept):
        """(aviso de lo que se perdería, líneas del paso con lo que se añade a la pieza para no perder nada)"""
        rows, note = list(rows), "So you do not lose what yours gives"
        for text in kept.added:
            position = next((i for i, (row, _) in enumerate(rows) if template(row) == template(text)), None)
            if position is None:
                rows.append((text, note))
            else:
                rows[position] = text, " · ".join(filter(None, (rows[position][1], note)))
        if kept.least_dps:
            rows.append((f"At least {kept.least_dps} DPS", "What your weapon has now"))
        return _losing(kept.lost), rows

    def _choose_replaced(self, outfit):
        """Dice qué anillo o amuleto cambiar para conseguir los atributos que faltan: el que menos haga perder."""
        final = {g.slot for g in self.wanted_gear if g.owned}
        for step, lacking, old in self.seeking:
            options, before = [], outfit.lack()
            for position, slot in enumerate(("Ring 1", "Ring 2", "Amulet")):
                item = self.me.equipment.get(slot)
                if slot in final or slot in self.kept_final:
                    continue
                item_class, base = slot_base(slot, item)
                kept = self._preserve(slot, item_class, base, [], self.me.level, extra=lacking)
                if not kept.lines or any(n > before.get(a, 0) for a, n in outfit.harm(slot, wear(slot, item_class, base, kept.lines)).items()):
                    continue
                options.append(((sum(kept.missing.values()), len(kept.lost), len(kept.lines), position), slot, item, item_class, base, kept))
            if not options:
                continue
            _, slot, item, item_class, base, kept = min(options, key=lambda o: o[0])
            wanted = {template(f"+1 to {a}") for a in lacking}
            rows = [(f"Change {slot}" + (f", {item.name or item.base}" if item else ", which is empty"), "Where you lose the least" if item else "")]
            rows += [(line, "It includes what yours gives" if item else "") if template(line) in wanted else (line, "So you do not lose what yours gives") for line in kept.lines]
            if kept.missing:
                rows.append((f"Still {_listed(kept.missing)} to find", "It does not fit in one piece. Try another one, runes or attribute passives."))
            start = next((i for i, line in enumerate(step.lines) if old and line == old[0]), len(step.lines))
            step.lines = [*step.lines[:start], *rows, *_losing(kept.lost), *step.lines[start + len(old):]]
            step.search = search_for(item_class, base, kept.lines)

    def _fit_gear(self, gear):
        """Coloca cada pieza cuando se pueda llevar sin dejar de poder llevar las demás, y dice qué falta si no se puede."""
        now, found, self.placed = self.me.level, [], []
        states = self.outfit.states
        left = sorted(gear, key=lambda g: (g[2].late, not g[2].late and (g[1] > now, max(g[1], now), not g[3]), g[0]))
        after_others = False
        while left:
            _, level, step, weapon, (slot, item_class, base, lines, end) = left.pop(self._next_piece(left, after_others))
            # Un arma que necesita antes otras piezas va con ellas, detrás.
            weapon = weapon and not step.late and not (after_others and level <= now)
            after_others |= not weapon
            first, last = self._span(level, weapon, end, step.late)
            piece = wear(step.title, item_class, base, lines)
            trial = put(self.outfit.worn, slot, piece)
            self.outfit.choose(trial, first, last)
            ready = last + 1
            while ready > first and not self.outfit.lack(trial, ready - 1, ready - 1):
                ready -= 1
            lacking = self.outfit.lack(trial, first, last)
            # Una provisional que tendría que esperar hasta después de caducar no espera: se dice lo que le falta.
            if lacking and ready <= last and not (step.until and states[ready].level > step.until):
                step.detail = " · ".join(filter(None, (step.detail, f"Wait until your passives give you {_listed(self.outfit.lack(trial, first, ready - 1))}")))
                level, weapon = max(level, states[ready].level), False
            elif lacking:
                step.lines.insert(0, self._lacking_line(lacking))
                for attribute, amount in lacking.items():
                    if attribute != "grip":
                        piece.effect.flat[ATTRIBUTES.index(attribute)] += amount
            self.outfit.coming = [c for c in self.outfit.coming if c.key != step.key]
            if worse := self.outfit.ahead(trial, slot)[0]:
                coming, more = worse[0]
                if _listed(more):
                    step.lines.insert(0, (f"Later you will need {_listed(more)}",
                                          f"{coming.piece.name} asks for it, and this swap takes it away. Look for it here or in another piece."))
            if step.key.startswith("gear:"):  # las provisionales no son seguras
                self.placed.append(Coming(step.key, slot, wear(step.title, item_class, base, lines), self._first_state(level, weapon, step.late),
                                          level <= now and not step.late))
            else:
                self.passing.append(Coming(step.key, slot, piece, self._first_state(level, weapon), level <= now, level))
            self.outfit.worn = trial
            found.append((level, step, weapon))
        return found

    def _first_state(self, level, weapon, late=False):
        """El primer estado del árbol en el que se llevaría una pieza. Las armas van antes que el árbol, salvo lo que se adelante de él; lo difícil, al acabarlo."""
        states, now = self.outfit.states, self.me.level
        if late:
            return len(states) - 1
        if level > now:
            return next((i for i, s in enumerate(states) if s.level >= level), len(states) - 1)
        return self.early if weapon else max((i for i, s in enumerate(states) if s.level <= now), default=0)

    def _span(self, level, weapon, end, late=False):
        """(primer estado, último): una pieza de una etapa solo tiene que poder llevarse hasta que acaba."""
        first = self._first_state(level, weapon, late)
        return first, max(first, max((i for i, s in enumerate(self.outfit.states) if s.level <= end), default=first))

    def _next_piece(self, left, after_others):
        """Posición de la primera pieza que ya se pueda llevar con lo puesto: así, las que dan atributos van antes que las que los piden."""
        seen = set()
        for position, (_, level, step, weapon, (slot, item_class, base, lines, end)) in enumerate(left):
            if level > self.me.level or step.late:
                break
            if slot in seen:  # la provisional va antes que la definitiva
                continue
            seen.add(slot)
            trial = put(self.outfit.worn, slot, wear(step.title, item_class, base, lines))
            if not self.outfit.lack(trial, *self._span(level, weapon and not after_others, end), True):
                return position
        return 0

    @staticmethod
    def _lacking_line(lacking):
        needs = {a: n for a, n in lacking.items() if a != "grip"}
        if not needs:
            return "Do not equip it with your other weapon", "Your passives do not let you hold both: replace the two at once."
        return f"First get {_listed(needs)}", "Without it you could not keep everything equipped. Try rings, an amulet, runes or attribute passives."

    def _growth(self, moves):
        """Las fases de los siguientes niveles. Cambiar al árbol de otra etapa va en las suyas."""
        begins = {}
        for move in moves:
            begins.setdefault(move.stage, move.level)

        def changing(move):
            return move.stage and move.level == begins[move.stage] and any(m.removed for m in moves if (m.stage, m.level) == (move.stage, move.level))

        found, groups = [], {}
        for move in moves:
            groups.setdefault((move.stage, not changing(move)), []).append(move)
        for (stage, growing), group in groups.items():
            chunks = self._chunks(group)
            for position, chunk in enumerate(chunks, 1):
                if growing:
                    found.append(self._tree_phase("", chunk, ""))
                    continue
                number = f" ({position} of {len(chunks)})" if len(chunks) > 1 else ""
                found.append(self._tree_phase(f"Level {chunk[0].level}: change to the next stage{number}", chunk, "The build uses another tree from here on."))
        return found

    def _chunks(self, moves):
        chunks = []
        for move in moves:
            if not chunks or sum(len(m.added) for m in chunks[-1]) >= self.size:
                chunks.append([])
            chunks[-1].append(move)
        return chunks

    def _tree_phase(self, title_of, moves, detail):
        steps, loose = [], []
        position = {id(s.passives): i for i, s in enumerate(self.outfit.states)}
        for move in moves:
            if lacking := self.help.get(position.get(id(move.taken))):
                steps.append(self._attribute_step(lacking))
        now = self.me.level

        def moving(move):
            """Las que ya tiene, pero en otro conjunto de armas."""
            before = self.outfit.states[position[id(move.taken)] - 1].passives if id(move.taken) in position else {}
            return {n: before[n] for n in move.added if n in before and n not in move.removed}

        for move in moves:  # cada cambio es un paso entero: lo que se devuelve y lo que se asigna con esos puntos
            big = self.tree.nodes[move.goal].is_goal
            if not big and not move.removed:  # las pequeñas sueltas van juntas al final de la fase
                loose.append(move)
                continue
            goal = self._line(move.goal)[0] if big else ""
            # Cada conjunto de armas tiene sus puntos. Las comunes se devuelven las últimas, porque pueden sostener a las otras.
            moved = moving(move)
            given = sorted(move.removed.items(), key=lambda found: (not found[1], found[1]))
            count = _count(len(move.added), "passive", "passives")
            if given:
                title = f"Refund {len(given)} and take {count}{f' to reach {goal}' if goal else ''}"
            else:
                title = f"Take {goal}" if len(move.added) == 1 else f"Take {count} to reach {goal}"
            steps.append(Step(f"in:{move.goal}:{move.added[move.goal]}{f':{move.level}' if given else ''}", title, "",
                              [self._refund_line(n, s) for n, s in given] + [self._take_line(n, s, move, moved=moved) for n, s in move.added.items()],
                              level=move.level if move.level > now else 0, goal=goal, safe=self._still_wears(position.get(id(move.taken))),
                              parts=[f"give:{n}:{s}" for n, s in given] + [f"take:{n}:{s}" for n, s in move.added.items()],
                              costs=[self._respec_price(move.level)] * len(given) + [self._respec_price(move.level) if n in moved else 0 for n in move.added], moved=moved,
                              when=[move.level] * len(given) + [move.since.get(n, move.level) for n in move.added]))
        if loose:
            found = [(n, s, m) for m in loose for n, s in m.added.items()]
            since, moved = loose[0].level, {n: s for m in loose for n, s in moving(m).items()}
            steps.append(Step(f"in:{sorted(n for n, _, _ in found)}", f"Take {_count(len(found), 'small passive', 'small passives')}", "",
                              [self._take_line(*one, near=True, moved=moved) for one in found], moved=moved,
                              costs=[self._respec_price(m.level) if n in moved else 0 for n, _, m in found], level=since if since > now else 0,
                              safe=all(self._still_wears(position.get(id(m.taken))) for m in loose),
                              parts=[f"take:{n}:{s}" for n, s, _ in found], when=[m.since.get(n, m.level) for n, _, m in found]))
        first, last = min([moves[0].level, *moves[0].since.values()]), moves[-1].level
        return Phase(title_of or self._levels(first, last), detail, steps, last, moves[-1].taken, moves)

    def _placed(self, node, weapon_set, near, moved=None):
        """Entre paréntesis, cómo encontrar una pasiva: muchas pequeñas se llaman igual."""
        where = [f"weapon set {weapon_set}"] if weapon_set else []
        if moved and node in moved:
            where.append(f"now in {_pool(moved[node])}" if moved[node] else "now shared")
        if near and not self.tree.nodes[node].is_goal and (place := self._landmark(node)):
            where.append(place[0].lower() + place[1:])
        return f" ({', '.join(where)})" if where else ""

    def _refund_line(self, node, weapon_set):
        name, text = self._line(node)
        return f"Refund {name}{self._placed(node, weapon_set, True)}", text

    def _take_line(self, node, weapon_set, move, near=False, moved=None):
        """Una pasiva por asignar, con el nivel que da su punto si hay que esperarlo."""
        name, text = self._line(node)
        level = move.since.get(node, move.level)
        return f"Take {name}{self._placed(node, weapon_set, near, moved)}", " · ".join(filter(None, (f"Level {level}" if level > self.me.level else "", moved and node in moved and "Refund it first, then take it again", text)))

    def _still_wears(self, index):
        """Si hasta ese estado del árbol se puede seguir llevando todo lo que se lleva ahora, sin esperar a las piezas del plan."""
        return index is None or not self.outfit.lack({slot: self._worn(slot, item) for slot, item in self.start.equipment.items()}, 1, index)

    @staticmethod
    def _levels(first, last):
        return f"Level {first}" if first == last else f"Levels {first} to {last}"

    def _add_later(self, phases, waiting, tree):
        """Reparte lo que exige más nivel del actual entre las fases que llegan a él, o crea las que falten."""
        for level, step in sorted(waiting, key=lambda w: w[0]):
            phase = next((p for p in phases if p.level >= level), None)
            if not phase:
                phase = Phase(self._levels(level, level), "", [], level, phases[-1].passives if phases else tree)
                phases.append(phase)
            step.level = level
            step.detail = " · ".join(filter(None, (f"From level {level}", step.detail)))
            phase.steps.append(step)

    # Resistencias

    def _resist_steps(self):
        """([(nivel, paso)], explicación de la fase)"""
        if not self.resists:
            return [], ""
        now, have = self.me.level, self.resists.values
        goals = {e: goal_at(self.goal, now, self.resists.caps[e]) for e in ELEMENTS}
        worn = have if self.me is self.start else character_resistances(self.start, self.quests).values
        self.progress.append(("Elemental resistances", round(sum(min(goals[e], max(0, worn[e])) for e in ELEMENTS)), max(1, sum(goals.values()))))
        need = {e: goals[e] - have[e] for e in ELEMENTS}
        steps = []
        if max(need.values()) > 0:
            if self.resists.quests:
                acts = {"Cold": ("Act 1", "Head of the Winter Wolf, dropped by Beira"), "Lightning": ("Act 2", "Sisters of Garukhan shrine"),
                        "Fire": ("Act 3", "The Flame Core, dropped by Blackjaw")}
                lines = [(f"+10% to {e} Resistance", " · ".join(acts[e])) for e in self.resists.quests]
                steps.append((now, Step(f"resist-quests:{self.resists.quests}", "Collect the permanent resistance rewards", "Free, from campaign quests", lines,
                                        parts=[f"quest:{e}" for e in self.resists.quests])))
                for element in self.resists.quests:
                    need[element] -= 10
            outfit = self.outfit

            def without_runes(slot, count, total):
                """La pieza sin los atributos que dan las runas que se sustituyen."""
                piece, item = self._worn(slot, self.me.equipment[slot]), self.me.equipment[slot]
                lost = wear("", "", "", [line for m in item.modifiers if "rune" in m.kind.lower() for line in m.lines]).effect.flat
                piece.effect.flat = [a - b * count / total for a, b in zip(piece.effect.flat, lost)]
                return piece

            def allowed(slot, count, total):
                piece = without_runes(slot, count, total)
                if outfit.harm(slot, piece):
                    return False
                outfit.worn[slot] = piece
                return True

            def chosen(piece):
                outfit.worn[piece.slot] = wear(piece.slot, piece.search.item_class, piece.base, piece.lines)

            if runes := choose_runes(self.me, need, allowed):
                for rune in runes:
                    if not rune.replaces:
                        self.resist_runes[rune.slot] = self.resist_runes.get(rune.slot, 0) + 1
                lines = [(f"{r.slot}: {r.name}", f"+{r.value}% to {r.element} Resistance"
                          + (" · replaces a rune, which is lost. You can still wear everything" if r.replaces else "")) for r in runes]
                steps.append((now, Step(f"resist-runes:{lines}", f"Add {_count(len(runes), 'resistance rune', 'resistance runes')}",
                                        "The cheapest fix", lines, parts=[f"resist-rune:{r.slot}:{r.name}" for r in runes])))
            def kept(slot, item_class, base, lines, need, given):
                chosen_yet = {e: goals[e] - n - have[e] for e, n in need.items()}  # lo que ya dan los cambios anteriores de esta fase
                missing = {e: n - chosen_yet.get(e, 0) for e, n in self._need(slot, now).items()}
                return self._preserve(slot, item_class, base, lines, now, missing, given=given)

            for piece in choose_pieces(
                    self.me, need, {g.slot for g in self.wanted_gear if g.owned}, lambda slot, *new: outfit.harm(slot, wear(slot, *new)), chosen,
                    kept if self.keep_stats else None):
                losing, rows = self._kept_rows(piece.wanted, piece.kept) if piece.kept else ([], piece.wanted)
                change = ", ".join(f"{e} {value:+.0f}%" for e, value in piece.change.items() if round(value))
                wearing = f"Wearing {piece.item.name}" if piece.item else "Empty slot"
                steps.append((now, Step(f"resist:{piece.slot}:{piece.base}:{piece.wanted}", f"{piece.slot}: one with more resistances", f"{change} · {wearing}",
                                        losing + rows, search=piece.search,
                                        craft=self._craft(piece.search.item_class, piece.base, piece.lines, False), slot=piece.slot)))
                self.passing.append(Coming(steps[-1][1].key, piece.slot, wear(piece.slot, piece.search.item_class, piece.base, piece.lines),
                                           self._first_state(now, False), True, now))
            left = [f"{e} at {goals[e] - value:.0f}%" for e, value in need.items() if value > 2]
            if left and (steps or now >= CAMPAIGN_END):
                self.notes.append(f"{'The resistance steps still leave' if steps else 'No single piece fixes your resistances:'} {' and '.join(left)}: look for more in the pieces you replace later.")
        final = self._final_caps()
        ends = {e: goal_at(self.goal, CAMPAIGN_END, max(final[e], self.resists.caps[e])) for e in ELEMENTS}
        slowly = ""
        if now < CAMPAIGN_END:
            steps.append((CAMPAIGN_END, Step("resist-endgame", f"Raise elemental resistances to {_each(ends)}",
                                             f"The campaign penalty grows from -{penalty(now)}% to -{penalty(CAMPAIGN_END)}% by then")))
            later = [level for level in range(now // 10 * 10 + 10, CAMPAIGN_END, 10)]
            marks = [f"{goal_at(self.goal, level)}% at level {level}" for level in later]
            slowly = f" It rises slowly while you level up: {', '.join([*marks, f'{_each(ends)} at level {CAMPAIGN_END}'])}."
        elif ends != goals:
            slowly = f" Your build raises the maximum: aim for {_each(ends)} once you have what gives it."
        current = ", ".join(f"{e} {have[e]:.0f}%" for e in ELEMENTS)
        return steps, (f"{'You have' if self.me is self.start else 'With the items you kept you have'} {current}. Aim for {_each(goals)} at your level before chasing damage or rare gems.{slowly} "
                       f"Chaos is at {have['Chaos']:.0f}% and can wait.")

    def _final_caps(self):
        """La resistencia máxima de cada elemento con las pasivas y las piezas del final de la build."""
        lines = [line for node, number in self.final_passives.items() if node in self.tree.nodes and number in (0, 1)
                 for line in self.tree.text(node)[1].split("; ")]
        last = {g.slot: g for g in sorted(self.wanted_gear, key=lambda g: g.item.end) if not g.slot.endswith(("Swap", "Set 3"))}
        return maximum_resistances([*lines, *(line for g in last.values() for line in g.wants)])

    def _lost_resistances(self, rows, current, level):
        """Aviso si la pieza de la build quita resistencias que hacen falta."""
        if not self.resists or not current or not rows:
            return []
        new, old = line_resistances(rows), line_resistances(line for m in current.modifiers for line in m.lines)
        level = max(level, self.me.level)
        grows = penalty(level) - penalty(self.me.level)
        lost = [f"{old[e] - new[e]:.0f}% {e}" for e in ELEMENTS if old[e] - new[e] > 0 and self.resists.values[e] - old[e] + new[e] < goal_at(self.goal, level, self.resists.caps[e]) + grows]
        return [(f"You would lose {', '.join(lost)} Resistance", "Make up for it in another piece before swapping.")] if lost else []

    # Habilidades

    @staticmethod
    def _meanwhile(gem_id, taken):
        """Gemas más fáciles de la misma familia que la build no usa ya."""
        gem = find_gem(gem_id)
        return [g for g in simpler_supports(gem) if g.name not in taken] if gem else []

    def _option_steps(self):
        """[(nivel, paso)] para cambiar la opción elegida en una pasiva de ascendencia por la que da la habilidad que pide la build."""
        steps = []
        for node, goals in self.option_goals.items():
            place = self.tree.nodes[node].name
            before = self.me.choices.get(node, 0) if node in self.me.passives else goals[0].choice  # al asignarla ya se elige
            for goal in goals:
                if goal.choice != before:
                    old = self.tree.text(node, before)[0] if before else ""
                    steps.append((goal.level, Step(f"option:{node}:{goal.choice}", f"Change {place} to {goal.title}" if old else f"Choose {goal.title} in {place}",
                                                   f"{f'In place of {old}. ' if old else ''}The build uses {goal.skill}, which this option grants",
                                                   costs=[self.tree.ascendancy_factor * self._respec_price(max(goal.level, self.me.level))] if old else [])))
                before = goal.choice
        for skill, (node, goal) in self.option_clash.items():
            self.notes.append(f"The build lists both {goal.skill} and {skill}, but {self.tree.nodes[node].name} only grants one of them. "
                              f"The plan goes for {goal.skill} ({goal.title}) and leaves {skill} out.")
        return steps

    def _skill_steps(self):
        """([(nivel, paso)], [pasos a largo plazo: gemas de linaje y últimos huecos], [paso con lo que la build no usa])"""
        mine = [(gem_name(s.gem), [gem_name(g) for g in s.supports]) for s in self.me.skills]
        steps, rare, used, have = [], [], set(), 0
        now = self.me.level
        wanted = [w for w in wanted_entries([*self.data.get("skills", []), *self.metas], now) if gem_name(w.entry["id"]) not in self.option_clash]
        ranking = rank(self.me, [w.entry for w in wanted])

        given = grants(self.me, [w.entry["id"] for w in wanted], [[g.unique, *g.rows] if g.unique else g.rows for g in self.wanted_gear if g.rows or g.unique])
        cut = [w for w in wanted if gem_name(w.entry["id"]) not in given]  # las demás abren sus huecos solas: no compiten por los orbes

        def worth(item):
            return ranking[item.entry["id"].rsplit("/", 1)[-1]]

        def mains(level):
            return main_gems(cut, ranking, level, self.rules.main)

        extended = []  # habilidades con más huecos de los que ya son viables
        wanted.sort(key=lambda w: -worth(w))  # lo que más daño hace, antes
        for item in wanted:
            gem_id = item.entry["id"]
            name, gem = gem_name(gem_id), find_gem(gem_id)
            asked = wanted_entries(item.entry.get("support_skills", []), now)
            supports = [(gem_name(s.entry["id"]), " · ".join(filter(None, (s.until, plain_text(s.entry)))), s.start) for s in asked]
            names = [s[0] for s in supports]
            hard = {}  # gema de linaje -> las que la sustituyen mientras tanto
            for position, support in enumerate(asked):
                found, title = find_gem(support.entry["id"]), names[position]
                easier = self._meanwhile(support.entry["id"], names)
                if found and found.kind == "l":
                    hard[title] = easier
                    note = "Lineage gem: leave it for later" + (f". Meanwhile: {easier[-1].name}" if easier else "")
                elif easier:
                    note = f"Until you can engrave it: {easier[-1].name}"
                else:
                    continue
                supports[position] = title, " · ".join(filter(None, (supports[position][1], note))), supports[position][2]
            same = [(sum(g in names for g in gems), gems) for n, gems in mine if n == name]
            grant = given.get(name)
            if grant and grant.owned and not same:  # la tiene, aunque aún no lleve gemas de asistencia
                same = [(0, [])]
            used.add(name)
            # En una metagema también se engarzan habilidades, que el personaje tiene aparte.
            inside = {gem_name(e["id"]) for e in item.entry.get("support_skills", []) if any(item.entry is meta for meta in self.metas)
                      and (found := find_gem(e["id"])) and found.kind not in ("s", "l")}
            used |= inside
            have += bool(same)
            level = max(item.start, gem.level if gem else 0)
            detail = " · ".join(filter(None, (item.until, plain_text(item.entry).partition("\n")[0])))
            gems = [*max(same)[1], *(n for n, _ in mine if n in inside)] if same else []
            places = assign(item, asked, gems, max(now, level), self.rules, mains, worth(item) > 0, grant)
            self.sockets |= {id(s.entry): file_level(p, self.rules, now) for s, p in zip(asked, places)}
            self._use_gems(item, asked, level, grant)
            waiting = {}  # hueco que aún no es viable -> gemas que van en él
            for support, title, place in zip(asked, names, places):
                if place.level != 0:
                    waiting.setdefault((place.number, place.level), []).append((title, support))
            closed = {id(support) for group in waiting.values() for _, support in group}
            opened = [s for s, support in zip(supports, asked) if id(support) not in closed]
            room = max((p.number for p in places if p.level == 0), default=0)
            orb = ""
            if grant:
                source = f"Granted by {grant.by}" if grant.by and not grant.owned else ""
                short = grant.explain(room) if grant.item and room > max(FREE, len(gems)) else ""
                orb = " · ".join(filter(None, (source, short and f"{room} support sockets: {short[0].lower()}{short[1:]}")))
            elif room > max(FREE, len(gems)):
                orb = f"Needs {room} support sockets: {ORBS[min(room, 5)]}"
            key = f"skill:{name}:{','.join(s for s, _, _ in opened)}"
            if waiting and not grant:
                extended.append(name)
            notes = {title: note for title, note, _ in supports}
            for (number, opens), group in sorted(waiting.items(), key=lambda w: w[0][0]):
                lines, parts, since = [], [], max(now, self.rules.level(5, True)) if opens is None else opens
                for title, support in group:
                    if support.end < since or title in gems:
                        continue
                    if title not in hard:
                        lines.append((f"Add {title}", notes[title]))
                        parts.append(f"gem:{name}:{title}")
                    elif hard[title] and not {g.name for g in hard[title]} & set(gems):
                        lines.append((f"Add {hard[title][-1].name}", f"In place of {title}, a lineage gem to leave for later"))
                        parts.append(f"gem:{name}:{hard[title][-1].name}")
                if not lines or item.end < since:
                    continue
                reason = "One of your main damage gems" if opens and number > 3 else "After your main damage gems" if opens is None else ""
                step = Step(f"sockets:{name}:{number}:{','.join(title for title, _ in group)}", f"{name}: {number} support sockets",
                            " · ".join(filter(None, (item.until, *((grant.explain(number),) if grant else (ORBS[min(number, 5)], reason))))), lines, parts=parts)
                if opens is None:
                    step.late, step.rank = True, 3 if number == 4 else 2
                    rare.append(step)
                else:
                    steps.append((opens, step))
            for title, easier in hard.items():
                if title not in gems:
                    rare.append(Step(f"lineage:{name}:{title}", f"{name}: get {title}",
                                     f"Lineage support gem. {rarity(title)}. It cannot be engraved from an Uncut Support Gem, only found or bought",
                                     [("Where to find it", where(title))] + [(f"Meanwhile: {g.name}", f"Same family, from an Uncut Support Gem of tier {g.tier}") for g in easier],
                                     level=self.lineage if self.lineage > now else 0, late=True, rank=tier(title), source=where(title)))
            if not same:
                before = any(gem_name(w.entry["id"]) == name and w.start < item.start for w in wanted)
                steps.append((level, Step(key, f"Change the support gems of {name}" if before else f"Get {name}",
                                          " · ".join(filter(None, (orb, detail))), [(s, note) for s, note, _ in opened], item.entry,
                                          parts=[f"gem:{name}:{s}" for s, _, _ in opened])))
                continue
            missing = [(f"Add {s}", " · ".join(filter(None, (start > now and f"From level {start}", note))))
                       for s, note, start in opened if s not in gems and s not in hard]
            available = {s for s, _, _ in opened}
            standing = {g.name for easier in hard.values() for g in easier}
            missing += [(f"Add {easier[-1].name}", f"In place of {title}, a lineage gem to leave for later") for title, easier in hard.items()
                        if title in available and title not in gems and easier and not {g.name for g in easier} & set(gems)]
            surplus = [(f"Remove {g}", "") for g in gems if g not in names and g not in standing] if missing else []
            if missing:
                parts = [f"{'gem' if row.startswith('Add ') else 'drop'}:{name}:{row.split(' ', 1)[1]}" for row, _ in missing + surplus]
                steps.append((level, Step(key, f"Adjust {name}", " · ".join(filter(None, (orb, detail))), missing + surplus, item.entry, parts=parts,
                                          **self._reshaping([row.removeprefix("Remove ") for row, _ in surplus], parts[len(missing):], level))))
        if not wanted:
            return steps, rare, []
        self.progress.append(("Skills", have, len(wanted)))
        if extended and (first := mains(MAX_LEVEL)):
            self.notes.append(f"The fourth and fifth support sockets go first to {', '.join(gem_name(g) for g in first)}: "
                              "the gems in the build that seem to deal the most damage. It is an estimate.")
        if self.me.passives and not self.me.skills:
            self.notes.append("The imported character has no gems: every skill shows as pending.")
        extra = list(dict.fromkeys(n for n, _ in mine if n not in used and n not in given and n not in self.option_clash))
        if not extra:
            return steps, rare, []
        return steps, rare, [Step(f"unused:{','.join(extra)}", "Remove the skills the build does not use",
                            "The .build format does not support meta gems. If the build uses one, add it under “Customise” so that the plan knows.", [(n, "") for n in extra],
                                  parts=[f"unused:{n}" for n in extra], **self._reshaping(extra, [f"unused:{n}" for n in extra], now))]

    # Equipo

    def _use_gems(self, item, asked, level, grant):
        """Apunta desde cuándo se usan una habilidad y lo que lleva engarzado, para mirar después los atributos."""
        owned = {}
        for skill in self.me.skills:
            owned[gem_name(skill.gem)] = max(skill.level, owned.get(gem_name(skill.gem), 0))
        gem, name = find_gem(item.entry["id"]), gem_name(item.entry["id"])
        if gem and not (grant and grant.item):  # la que da un objeto no exige los de su gema
            self.gem_uses.append(_GemUse(gem, level, item.end, False, owned.get(gem.name)))
        names = [gem_name(s.entry["id"]) for s in asked]
        for support in asked:
            gem = find_gem(support.entry["id"])
            if not gem:
                continue
            start, end = max(level, support.start, self.sockets.get(id(support.entry), 0)), min(item.end, support.end)
            if gem.kind not in ("s", "l"):  # una habilidad dentro de una metagema
                self.gem_uses.append(_GemUse(gem, max(start, gem.level), end, False, owned.get(gem.name), name))
                continue
            if gem.kind == "l" and start < self.lineage:
                if easier := self._meanwhile(support.entry["id"], names):
                    self.gem_uses.append(_GemUse(easier[-1], start, min(end, self.lineage - 1), True, owner=name))
                start = self.lineage
            self.gem_uses.append(_GemUse(gem, start, end, True, owner=name, fixed=gem.kind == "l" and bool(self._meanwhile(support.entry["id"], names))))

    def _gem_needs(self, level):
        """([(gema, su nivel, lo que exige)], [gemas de asistencia], lo que suman estas) de la build a un nivel del personaje.

        Se cuenta con subir cada habilidad en cuanto se pueda; las que ya se tienen, de momento, al nivel que tienen.
        """
        uses = [u for u in self.gem_uses if u.start <= level <= u.end]
        skills = {}
        for use in uses:
            if not use.support:
                grown = usable_level(use.gem, level, self.gem_level)
                number = grown if use.level is None else use.level if level <= self.me.level else max(use.level, grown)
                skills[use.gem.name] = use.gem, number, gem_needs(use.gem, number)
        supports = [u.gem for u in uses if u.support]
        return list(skills.values()), supports, support_needs(supports)

    def _gem_attribute_steps(self):
        """[(nivel, paso)] con los atributos que faltarán para las gemas de la build, contando con las pasivas y las piezas del plan.

        Aquí el árbol no se cambia por ellas: solo se eligen las pasivas de atributo libres. De lo demás se ocupa make_plan con «early_tree».
        """
        if not self.me.passives or not self.gem_uses:
            return []
        states, now, dressed = self.outfit.states, self.me.level, self._dressing()

        # Las gemas van antes de tocar el árbol, salvo lo que se adelante: a su nivel se mira al empezar y al acabar lo que se puede hacer ya.
        moments = [(self.early, now)] + [(max(i for i, s in enumerate(states) if s.level <= level), level) for level in range(now, MAX_LEVEL + 1)]
        found = []  # [(nivel, lo que falta)]
        for index, level in moments:
            skills, _, total = self._gem_needs(level)
            needs, worn = [n for _, _, n in skills], dressed(index, level)
            self.for_gems |= set(self.outfit.choose_for_gems(index, worn, needs, total))
            found.append((level, self.outfit.gem_lack(index, worn, needs, total)))
        gaps = {}  # posición en la que empieza a faltar -> {atributo: última en la que falta}
        for attribute in ATTRIBUTES:
            first = None
            for position, (_, lacking) in enumerate([*found, (0, {})]):
                if attribute in lacking and first is None:
                    first = position
                elif attribute not in lacking and first is not None:
                    gaps.setdefault(first, {})[attribute] = position - 1
                    first = None
        steps = []
        for first, ends in sorted(gaps.items()):
            step = self._gem_attribute_step(first, ends, found)
            # Los dos primeros momentos son del nivel actual, y las gemas de ahora se miran en el primero.
            self.gem_help += [(step.key, max(0, first - 1), max(0, last - 1), a, max(lacking.get(a, 0) for _, lacking in found[first:last + 1]))
                              for a, last in ends.items()]
            steps.append((found[first][0], step))
        return steps

    def _gem_demands(self, phases):
        """[GemStep] de los pasos de gemas, para saber cuáles no se podrían usar al posponer otras cosas."""
        states, now = self.outfit.states, self.me.level
        known = {gem.name: gem for gem in all_gems() if gem.kind in ("s", "l")}
        new = {use.gem.name: use.gem for use in self.gem_uses if not use.support and use.level is None}
        nothing, found = (0, 0, 0), []
        for step in (s for phase in phases for s in phase.steps):
            kind, _, rest = step.key.partition(":")
            if kind not in ("skill", "sockets", "lineage"):
                continue
            level = MAX_LEVEL if step.late else max(now, step.level)
            first = len(states) - 1 if step.late else self.early if level <= now else max(i for i, s in enumerate(states) if s.level <= level)

            def skill(name):
                return gem_needs(new[name], usable_level(new[name], level, self.gem_level)) if name in new else nothing

            def support(name, sign=1):
                return tuple(sign * n for n in support_needs([known[name]])) if name in known else nothing

            parts = {}
            for part in step.parts or ([step.key] if kind == "lineage" else []):
                name = part.partition("#")[0].split(":", 2)[2]
                parts[part] = (nothing, support(name, -1)) if part.startswith("drop:") else (nothing if name in known else skill(name), support(name))
            found.append(GemStep(step.key, first, level - now, skill(rest.partition(":")[0]) if kind == "skill" else nothing, parts))
        return found

    def _demands(self, phases):
        """Lo que se exige en cada momento del plan y qué pasos lo consiguen (Outfit.moments), para saber qué deja de hacer falta al posponerlos."""
        got, parts = {}, {}
        for step in (s for phase in phases for s in phase.steps):
            kind, _, rest = step.key.partition(":")
            if kind == "skill" and step.title.startswith("Get "):
                got.setdefault(rest.partition(":")[0], step.key)
            if kind == "lineage":
                parts.setdefault(rest, step.key)
            for part in step.parts:
                if part.startswith("gem:"):
                    parts.setdefault(part[4:].partition("#")[0], part)

        def where(use):
            """Las claves sin las que esa gema no se usaría."""
            own = parts.get(f"{use.owner}:{use.gem.name}") if use.owner and not use.fixed else None
            return {key for key in (own, got.get(use.owner or use.gem.name)) if key}

        found = [(index, level, [], []) for index, level, *_ in self.moments[:1]]
        for index, level, *_ in self.moments[1:]:
            uses = [u for u in self.gem_uses if u.start <= level <= u.end]
            needs = {gem.name: needs for gem, _, needs in self._gem_needs(level)[0]}
            found.append((index, level, [(u.gem.name, needs[u.gem.name], where(u)) for u in uses if not u.support],
                          [(support_needs([u.gem]), where(u)) for u in uses if u.support]))
        return found

    def _pieces(self):
        """[(estado del árbol, nivel, Coming)] de las piezas con las que cuenta el plan, en el orden en que se ponen."""
        starts = {self._gear_key(g): MAX_LEVEL if g.late else g.level for g in self.wanted_gear}
        pieces = [(c.first, starts.get(c.key, c.level), c) for c in self.placed]
        pieces += [(f.index, f.level, f.coming) for f in self.fits if self._before_final(f)]
        return sorted(pieces, key=lambda p: (p[1], p[0]))

    def _dressing(self):
        """Función que da el equipo que llevaría en un estado del árbol y a un nivel, con las piezas del plan ya puestas."""
        pieces = self._pieces()
        wearing = {slot: self._worn(slot, item) for slot, item in self.me.equipment.items()}

        def dressed(index, level):
            worn = wearing
            for first, start, coming in pieces:
                if first <= index and start <= level:
                    worn = put(worn, coming.slot, coming.piece)
            return worn

        return dressed

    # Cambiar antes el árbol, para no buscar fuera los atributos que puede dar.

    def _moments(self):
        """[(estado, nivel, equipo, gemas de habilidad, gemas de asistencia)] de todo el plan; el primero, tal como está el personaje ahora."""
        states, now = self.outfit.states, self.me.level
        if not self.me.passives:
            return []
        dressed = self._dressing()
        found = [(0, now, {slot: self._worn(slot, item) for slot, item in self.start.equipment.items()}, [], (0, 0, 0))]
        places = [(self.early, now)] + [(max(i for i, s in enumerate(states) if s.level <= level), level) for level in range(now, MAX_LEVEL + 1)]
        for index, level in places:
            skills, _, total = self._gem_needs(level)
            found.append((index, level, dressed(index, level), [(f"{gem.name} at level {number}", needs) for gem, number, needs in skills], total))
        return found

    def _bare(self):
        """El personaje sin nada de lo que el plan ha tenido que pedir fuera ni las pasivas que conserva de más: lo que da la build por sí sola."""
        extra = set(self.kept_passives) - set(self.final_tree)
        # Los dos primeros estados son el árbol que ya tiene.
        states = [s if i < 2 else State(s.level, {n: w for n, w in s.passives.items() if n not in extra}, s.ascendancy)
                  for i, s in enumerate(self.outfit.states)]
        outfit = self._outfit(states)
        outfit.choices, outfit._effects = dict(self.outfit.choices), {}
        return outfit

    @staticmethod
    def _margins(outfit, moments):
        return [outfit.margin(index, worn, skills, supports) for index, _, worn, skills, supports in moments]

    def shortfall(self):
        """(atributos que faltarían en el peor momento, sin contar lo que se busque fuera; pasivas de más; cambios): cuanto menos, mejor."""
        margins = self._margins(self._bare(), self.moments[1:])
        return sum(max([0, *(-m[i][0] for m in margins)]) for i in range(3)), len(set(self.kept_passives) - set(self.final_tree)), len(self.swaps)

    def helpful_state(self):
        """(estado del árbol al que conviene llegar antes de buscar gemas y armas, porque da atributos que faltan ahora; lo que da). (0, {}) si no compensa."""
        now, states = self.me.level, self.outfit.states
        if not self.me.passives or not self.tree_moves or self.trial_first:
            return 0, {}
        dressed = {slot: self._worn(slot, item) for slot, item in self.me.equipment.items()}
        ready = {self._gear_key(g) for g in self.wanted_gear if g.weapon and not g.late and g.level <= now}
        for coming in self.placed:
            if coming.key in ready:
                dressed = put(dressed, coming.slot, coming.piece)
        skills, _, total = self._gem_needs(now)
        asked = [(f"{gem.name} at level {number}", needs) for gem, number, needs in skills]
        bonus, self.outfit.bonus = self.outfit.bonus, []
        self.outfit._effects = {}

        def lacking(index):
            return [(max(0, -left), who) for left, who in self.outfit.margin(index, dressed, asked, total)]

        position = {id(s.passives): i for i, s in enumerate(states)}
        ends = [position[id(chunk[-1].taken)] for chunk in self.tree_moves]
        before = lacking(0)
        after = {index: lacking(index) for index in ends}
        self.outfit.bonus, self.outfit._effects = bonus, {}
        # Si adelantar el árbol quitara de un atributo lo que da de otro, no compensa.
        worth = {index: sum(n for n, _ in found) for index, found in after.items() if all(n <= b for (n, _), (b, _) in zip(found, before))}
        worth = {index: left for index, left in worth.items()
                 if any(b > 0 and b - n >= WORTH_CHANGING * b for (n, _), (b, _) in zip(after[index], before))}
        if not worth:
            return 0, {}
        best = next(index for index in ends if worth.get(index) == min(worth.values()))
        return best, {a: (int(b - n), who) for a, (b, who), (n, _) in zip(ATTRIBUTES, before, after[best]) if b > n}

    def _early_reason(self):
        gains = [f"+{amount} {attribute} for {who}" for attribute, (amount, who) in self.helpful_state()[1].items()]
        return "Do this before the steps below: it covers attributes you are missing now" + (f" ({_listed_text(gains)})." if gains else ".")

    def useful_swaps(self):
        """{pasiva que ya tiene: atributo} que cubre lo que falta ahora o más adelante sin quitar nada que se vaya a necesitar."""
        if not self.moments:
            return {}
        outfit, moments, swaps = self._bare(), self.moments, dict(self.swaps)
        choice = [n for n, weapon_set in self.me.passives.items() if not weapon_set and self.me.attributes.get(n) in ATTRIBUTES
                  and "a" in self.tree.nodes[n].flags]
        closed = set()  # atributos para los que ya no se encuentra ninguna
        margins = self._margins(outfit, moments)
        original = margins

        def undo(attribute, first):
            """Quita los cambios a ese atributo si no llegan a dar una parte razonable de lo que faltaba."""
            nonlocal margins
            i = ATTRIBUTES.index(attribute)
            if margins[first][i][0] - original[first][i][0] < WORTH_CHANGING * -original[first][i][0]:
                for node in [n for n, a in swaps.items() if a == attribute]:
                    outfit.choices[node] = self.me.attributes[node]
                    del swaps[node]
                outfit._effects = {}
                margins = self._margins(outfit, moments)

        while True:
            gaps = {}
            for i, attribute in enumerate(ATTRIBUTES):
                # Lo que falta antes de adelantar el árbol lo arregla él.
                short = [p for p, m in enumerate(margins) if m[i][0] < 0 and (p or not self.early)]
                if short and self._lasting(short, moments):
                    gaps[attribute] = short
            attribute = max((a for a in gaps if a not in closed), key=lambda a: max(-margins[p][ATTRIBUTES.index(a)][0] for p in gaps[a]), default=None)
            if attribute is None:
                return swaps
            i, short = ATTRIBUTES.index(attribute), gaps[attribute]
            needed = [outfit.states[moments[p][0]].passives for p in short]
            spare = [min(m[k][0] for m in margins) for k in range(3)]
            options = [n for n in choice if n not in swaps and outfit.choices[n] != attribute and all(n in passives for passives in needed)]
            options.sort(key=lambda n: (n not in self.final_tree, -spare[ATTRIBUTES.index(outfit.choices[n])], n))
            found, tried = None, set()
            for node in options:
                old = outfit.choices[node]
                if (old, node in self.final_tree) in tried:  # las demás de ese atributo darían lo mismo
                    continue
                tried.add((old, node in self.final_tree))
                outfit.choices[node], outfit._effects = attribute, {}
                trial, k = self._margins(outfit, moments), ATTRIBUTES.index(old)
                if all(new[k][0] >= min(0, m[k][0]) for new, m in zip(trial, margins)):
                    found = node, trial
                    break
                outfit.choices[node], outfit._effects = old, {}
            if not found:
                closed.add(attribute)
                undo(attribute, short[0])
                continue
            swaps[found[0]], margins = attribute, found[1]

    def _lasting(self, short, moments):
        """Si merece la pena gastar por esos momentos: faltan ya, son de una pieza o no los resuelve pronto el propio plan."""
        first, last = moments[short[0]][1], moments[short[-1]][1]
        return first <= self.me.level or last == MAX_LEVEL or last - first >= SHORT_WAIT

    def _swap_steps(self):
        """Un paso por cada atributo al que cambiar pasivas que ya tiene."""
        steps, groups = [], {}
        for node, attribute in self.swaps.items():
            groups.setdefault(attribute, []).append(node)
        for attribute, nodes in groups.items():
            outfit = self._bare()
            outfit.choices, outfit._effects = {**outfit.choices, **{n: self.me.attributes[n] for n in self.swaps}}, {}
            i = ATTRIBUTES.index(attribute)
            asked = {}  # quién lo pide -> (nivel, lo que faltaría sin el cambio)
            for (_, level, *_), margin in zip(self._moments(), self._margins(outfit, self._moments())):
                left, who = margin[i]
                if left < 0:
                    who = who.partition(" at level ")[0]
                    asked[who] = min(asked.get(who, (level, 0))[0], level), max(asked.get(who, (level, 0))[1], -left)
            reasons = [f"{who} (+{amount} {'now' if level <= self.me.level else f'from level {level}'})" for who, (level, amount) in asked.items()]
            lines = [(f"{self.me.attributes[n]} → {attribute}", self._landmark(n)) for n in nodes]
            count = _count(len(nodes), "attribute passive", "attribute passives")
            steps.append(Step(f"swap:{attribute}:{sorted(nodes)}", f"Change {count} to {attribute}",
                              " · ".join(filter(None, (f"Needed for {_listed_text(reasons[:3])}" if reasons else "",
                                                       "You keep the passives: refund mode at the NPC lets you pick another attribute"))),
                              lines, parts=[f"swap:{n}:{attribute}" for n in nodes], costs=[self._respec_price(self.me.level) // 2] * len(nodes)))
        return steps

    def _landmark(self, node):
        """La notable más cercana a una pasiva, para encontrarla: todas las de atributo se llaman igual."""
        seen, queue = {node}, [node]
        for place in queue:
            if self.tree.nodes[place].worth == 1:
                return f"Near {self.tree.nodes[place].name}"
            queue += (near := [n for n in self.tree.nodes[place].ordered if n not in seen])
            seen.update(near)
        return ""

    def _gem_attribute_step(self, first, ends, found):
        """El paso para lo que empieza a faltar en «first»; «ends» es {atributo: última posición de «found» en la que falta}."""
        level, lacking = found[first]
        lacking = {a: lacking[a] for a in ends}
        skills, supports, total = self._gem_needs(level)
        lines, most_lacking, asking = [], {}, []
        for attribute, last in ends.items():
            i = ATTRIBUTES.index(attribute)
            most = max((n[i] for _, _, n in skills), default=0)
            if total[i] >= most:
                count = sum(bool(g.weights[i]) for g in supports)
                asking.append("your support gems")
                lines.append((f"Your support gems need {total[i]} {attribute}", f"5 for each of the {count} that use it, in all your skills together"))
            else:
                gem, number, _ = next(s for s in skills if s[2][i] == most)
                asking.append(gem.name)
                lines.append((f"{gem.name} needs {most} {attribute} at level {number}", "Until you have it, use the gem at a lower level"))
            worst = max(range(first, last + 1), key=lambda p: found[p][1][attribute])
            most_lacking[attribute] = found[worst][1][attribute]
            if found[worst][1][attribute] > lacking[attribute]:
                lines.append((f"+{found[worst][1][attribute]} {attribute} by level {found[worst][0]}", "As your gems level up and you add support gems"))
            if last + 1 < len(found):
                after = found[last + 1][0]
                when = f"at level {after}" if after > self.me.level else "once you finish the changes for your current level"
                lines.append((f"Your plan covers the {attribute} {when}", "With its passives and gear. You can also wait until then"))
        step = self._attribute_step(most_lacking)  # que lo que se busque sirva hasta el final
        step.key, step.title = f"gem-attributes:{level}:{_listed(lacking)}", f"Get {_listed(lacking)} to use {_listed_text(list(dict.fromkeys(asking)))}"
        step.detail = "For the gems of the build, not for what you use now. Try rings, an amulet, runes or attribute passives"
        step.lines = lines + step.lines
        return step

    def _read_gear(self):
        """[_GearGoal] de lo que pide la build desde el nivel actual."""
        found = []
        wanted = wanted_entries(self.data.get("inventory_slots", []), self.me.level)
        # Si un hueco cambia de pieza con el nivel, su objetivo es la que toca ahora.
        for item in sorted(wanted, key=lambda w: (w.start > self.me.level, w.start)):
            entry = item.entry
            place = entry["inventory_id"], entry.get("slot_x") or 0
            slot = SLOTS.get(place) or f"{place[0]}{f' ({place[1] + 1})' if place[1] else ''}"
            current = self.me.equipment.get(slot)
            unique = str(entry.get("unique_name") or "").strip()
            names = {n.casefold() for n in (current.name, current.base) if n} if current else set()
            rows = [line.strip() for line in plain_text(entry).splitlines() if line.strip()]
            # Path of Building pone el nombre de la pieza en las primeras líneas.
            titled = current and current.rarity in ("Rare", "Unique") and current.name.casefold() in {r.casefold() for r in rows[:2]}
            known = find_gear(unique) if unique else None
            asked = [unnumbered(row) for row in (rows if unique else rows[1:])] or (known.modifiers if known else [])
            # La unción se pone después: la pieza no tiene que traerla, y no se cuenta con los atributos de una difícil.
            anointed = [row for row in asked if slot == "Amulet" and find_anoint(row)]
            anoints = asked_anoints(anointed, self.words)
            if self.anoints or any(not a.easy for a in anoints):
                asked = [row for row in asked if row not in anointed]
            wants, own = list(map(without_mark, asked)), [row for row in asked if without_mark(row) == row and row not in anointed]
            socketed = [without_mark(row) for row in asked if without_mark(row) != row]
            stated = next(filter(None, map(find_base, (known.base if known else "", *rows[:3]))), None)
            base = stated or slot_base(slot, current)
            level, item_level = max(item.start, *(gear_level(name) for name in (unique, *rows[:2]))), 0
            if base and not unique and not slot.startswith(("Flask", "Charm")):
                item_level = max((needed_tier(*base, row) for row in own), default=0)
                level = max(level, item_level * 4 // 5)  # el juego exige el 80 % del nivel del modificador
            if base:  # algunas builds nombran las runas en vez de decir lo que dan
                known_runes = {a.name.casefold() for a in fitting(base[0])}
                socketed += [row for row in own if row.casefold() in known_runes]
                own = [row for row in own if row.casefold() not in known_runes]
            late = bool(unique) and tier(unique) < self.hard_uniques and item.end >= max(level, self.lineage)
            level = max(level, self.lineage) if late else level
            named = bool(unique.casefold() in names if unique else titled)
            own = [row for row in own if unique or not find_base(row)]
            met = [] if unique else modifiers_met(own, slot, stated, current, self.match)
            title = f"{slot}: {unique or (rows[0] if rows else 'no details given')}"
            found.append(_GearGoal(item, slot, title, unique, rows, asked, wants, own, stated, base, named, met,
                                   named or bool(own) and len(met) == len(own), place[0].startswith(("Weapon", "Offhand")), level, item_level,
                                   late, asked_runes(socketed, base[0]) if base and self.runes else [], anoints))
        return found

    @staticmethod
    def _gear_key(goal):
        return f"gear:{goal.slot}:{goal.item.start}:{goal.unique or plain_text(goal.item.entry)}"

    def _gear_steps(self):
        """[(nivel, paso, si es un arma)] de las piezas que no se sabe que estén conseguidas, de más fácil a más difícil."""
        steps, alternatives, seen = [], [], set()
        for goal in self.wanted_gear:
            item, slot, unique, rows, wants, own, stated, base = goal.item, goal.slot, goal.unique, goal.rows, goal.wants, goal.own, goal.stated, goal.base
            level, item_level, entry, current = goal.level, goal.item_level, item.entry, self.me.equipment.get(slot)
            current_target = slot not in seen
            seen.add(slot)
            if goal.owned or slot in self.kept_final and current_target:
                continue
            wearing = f"Wearing {current.name}" if current else "Empty slot"
            search, recipe, kept, extra = None, None, None, []
            losing = [] if self.keep_stats else self._lost_resistances(wants, current, level)
            preserving = self.keep_stats and current and base and not slot.startswith(("Flask", "Charm"))
            if unique and base:
                search = sample_unique(unique, *base, own)
                if preserving:
                    sample = replace(search, modifiers=[Modifier("", lines=[settle(row)]) for row in wants])
                    losing = _losing(losses(self.me, slot, sample, self._need(slot, max(level, self.me.level)), self._skill_ids()))
            elif base and not slot.startswith(("Flask", "Charm")):
                usable, asking = [settle(row) for row in own if needed_tier(*base, row)], [settle(row) for row in own]
                if preserving:
                    kept = self._preserve(slot, *base, asking, max(level, item_level), self._need(slot, max(level, self.me.level)))  # el nivel de objeto no es el del personaje
                    losing, extra = self._kept_rows([], kept)
                    usable, asking = [row for row in kept.lines if needed_tier(*base, row)], kept.lines
                least = kept.least_dps if kept else 0
                search = search_for(*base, add_up(usable), least) if usable or least else None
                recipe = self._craft(*base, asking, bool(stated))
            step = Step(self._gear_key(goal), goal.title, " · ".join(filter(None, (
                unique and rarity(unique), wearing, goal.met and f"{len(goal.met)} of {_count(len(goal.own), 'modifier', 'modifiers')} done",
                item_level > self.me.level and f"Needs item level {item_level}", item.until))),
                losing + self._compare(goal.asked, current, goal.met) + extra, entry, search=search, craft=recipe, slot=slot, met=len(goal.met), late=goal.late)
            if unique:
                step.rank, step.source = tier(unique), where(unique)
                if step.source:
                    step.lines.insert(0, ("Where to find it", step.source))
                if goal.late and level > self.me.level:
                    step.level = level
            effort = 3 - step.rank, max(level, item_level)
            change = slot, *(base or ("", "")), [*wants, *kept.added] if kept else wants, item.end
            steps.append((effort, level, step, goal.weapon, change))
            # Si la build ya lleva otra pieza antes en ese hueco, la intermedia es esa.
            if self.stand_ins and current_target and base and not slot.startswith(("Flask", "Charm")) and (unique or max(level, item_level) > self.me.level):
                steps += self._stand_in_steps(goal, rows[0] if rows else slot, level, wearing, preserving)
            if unique and base and current_target and self.options and (options := self._options_step(goal)):
                alternatives.append((max(self.me.level, options.level), options, goal))
        if self.wanted_gear:
            self.progress.append(("Gear", self.gear_done, len(self.wanted_gear)))
        found = self._fit_gear(steps)
        for level, step, goal in alternatives:  # detrás de la rara que sirve para lo mismo
            after = next((i + 1 for i, (_, s, _) in enumerate(found) if s.key.startswith(f"stand-in:{goal.slot}:")), 0)
            found.insert(after, (level, step, found[after - 1][2] if after else goal.weapon))
        return found

    def _stand_in_steps(self, goal, name, level, wearing, preserving):
        """Las piezas raras de un hueco hasta la de la build, como las quiere _fit_gear: la de ahora y, según se sube de nivel, otras con mejor base."""
        slot, base, entry, now, found = goal.slot, goal.base, goal.item.entry, self.me.level, []
        current = self.me.equipment.get(slot)
        for start in (now, *milestones(*base, now, level)):
            # Las de más adelante no se comparan con los atributos de hoy: lo que les falte lo dice _fit_gear.
            easier = stand_in(*base, goal.own, current, start, (lambda *new: self.outfit.harm(slot, wear(slot, *new))) if start == now else lambda *new: {})
            if not easier:
                continue
            losing, rows, search = [], easier.wanted, easier.search
            if preserving:
                kept = self._preserve(slot, base[0], easier.base, easier.lines, start)
                losing, rows = self._kept_rows(rows, kept)
                easier.lines, search = kept.lines, search_for(base[0], easier.base, kept.lines, kept.least_dps)
            later = start > now
            step = Step(
                f"stand-in:{slot}:{easier.wanted}", f"{slot}: rare {easier.base}, stand-in for {goal.unique or name}" if later else f"{slot}: rare stand-in for {goal.unique or name}",
                "A better base for your level by then" if later else f"{wearing} · Similar stats, much easier to find",
                losing + rows + ([] if later else self._runes_meanwhile(goal, base[0])), {k: entry[k] for k in ("inventory_id", "slot_x", "slot_y") if k in entry}, search=search,
                craft=None if later else self._craft(base[0], easier.base, easier.lines, False), slot=slot, optional=True)
            found.append(((0, start if later else 0), start, step, goal.weapon, (slot, base[0], easier.base, easier.lines, MAX_LEVEL)))
        for (_, _, step, _, _), end in zip(found, [start for _, start, *_ in found[1:]] + [level]):
            step.until = end - 1
        return found

    def _options_step(self, goal):
        """Varios únicos más fáciles que el de la build que se le parecen, para que el usuario elija, o None."""
        slot, unique, now = goal.slot, goal.unique, self.me.level
        if tier(unique) == 3 and goal.level <= now:  # es de los corrientes: no hay nada más fácil
            return None
        found = similar(unique, goal.base[0], goal.own, self.words, max(now, goal.level - 1),
                        lambda base, lines: not self.outfit.harm(slot, wear(slot, goal.base[0], base, lines)), self.options)
        current = self.me.equipment.get(slot)
        if not found or current and current.name in {o.name for o in found}:
            return None
        found.sort(key=lambda o: max(now, o.level))
        lines = [(o.name, "\n".join(filter(None, (" · ".join(o.lines), o.downside and f"Downside: {o.downside}", " · ".join(filter(None, (
            o.base, rarity(o.name), o.level > now and f"From level {o.level}"))), has_place(o.name) and where(o.name))))) for o in found]
        names = [o.name for o in found]
        key = f"options:{slot}:{unique}:{','.join(names)}"
        self.passing += [Coming(key, slot, wear(o.name, goal.base[0], o.base, o.lines), self._first_state(max(now, o.level), goal.weapon), o.level <= now, o.level)
                         for o in found]
        return Step(key, f"{slot}: easier uniques until {unique}",
                    "Any one of these: easier to get, and similar or useful to your build. Unless noted, they drop anywhere, "
                    "or try an Orb of Chance on a Normal item of the same base", lines, instead=goal.item.entry, options=names, slot=slot, optional=True,
                    level=found[0].level if found[0].level > now else 0)

    # Runas

    def _meanwhile_rune(self, wanted, item_class):
        """La runa barata para ese hueco: de la familia que pide la build o, si no la hay, una que siempre ayude."""
        level = self.me.level
        if found := cheaper(wanted.rune, item_class, level):
            return found
        return wanted.rune if not wanted.rune.hard and wanted.rune.level <= level else usual(item_class, self.words, level)

    def _runes_meanwhile(self, goal, item_class):
        found = [(w.count, self._meanwhile_rune(w, item_class)) for w in goal.runes]
        return [(f"Rune for now: {Wanted(count, rune).title}", rune.text) for count, rune in found if rune]

    def _rune_steps(self):
        """([paso para ahora], [(nivel, paso)], [pasos a largo plazo])"""
        if not self.runes:
            return [], [], []
        now, lines, parts, later, late = self.me.level, [], [], [], []
        for slot, item in self.me.equipment.items():
            free, place = item.free_sockets - self.resist_runes.get(slot, 0), slot_base(slot, item)
            if free <= 0 or not place:
                continue
            goal = self._goal_for(slot)
            asked = goal.runes if goal and goal.base and goal.base[0] == place[0] else []
            if goal and goal.owned and any(not w.rune.hard and w.rune.level <= now for w in asked):
                continue  # ya es la pieza definitiva: se ponen las suyas
            runes = [rune for w in asked for rune in [self._meanwhile_rune(w, place[0])] * w.count if rune]
            if not runes and (rune := usual(place[0], self.words, now)):
                runes = [rune] * free
            for rune in dict.fromkeys(runes[:free]):
                final = next((w.rune.name for w in asked if w.rune.family == rune.family and w.rune != rune), "")
                parts.append(f"rune-now:{slot}:{rune.name}")
                lines.append((f"{slot}: {Wanted(runes[:free].count(rune), rune).title}", " · ".join(filter(None, (
                    rune.text, f"Later: {final}" if final else "" if asked else "Your build does not say which rune goes here")))))
        steps = [Step(f"runes-now:{[title for title, _ in lines]}", "Fill your empty rune sockets", "", lines, parts=parts)] if lines else []
        for goal in self.wanted_gear:
            item, wanted = self.me.equipment.get(goal.slot), goal.runes
            if goal.item.end < MAX_LEVEL:  # no se gastan las caras en una pieza que se va a cambiar
                swapped = [(w.count, cheaper(w.rune, goal.base[0], goal.level) if w.rune.hard else w.rune) for w in wanted]
                wanted = [Wanted(count, rune) for count, rune in swapped if rune]
            if goal.owned and item:
                have = asked_runes([line for m in item.modifiers if "rune" in m.kind.lower() for line in m.lines], goal.base[0])
                wanted = [w for w in wanted if not any(h.rune.family == w.rune.family and h.rune.grade >= w.rune.grade and h.count >= w.count for h in have)]
            for hard in (False, True):
                some = [w for w in wanted if (w.rune.hard or goal.late) == hard]
                if not some:
                    continue
                titles = [w.title for w in some]
                step = Step(f"runes:{goal.slot}:{goal.item.start}:{titles}", f"{goal.slot}: add {_listed_text(titles)}",
                            f"In {goal.unique or goal.rows[0]}", [(w.title, " · ".join(filter(None, (w.rune.text, self._rune_source(w.rune))))) for w in some],
                            late=hard, rank=tier(goal.unique) if goal.late else 2, parts=[f"rune:{goal.slot}:{goal.item.start}:{t}" for t in titles])
                level = max(goal.level, *(w.rune.level for w in some))
                if hard:
                    step.level = level if level > now else 0
                    late.append(step)
                else:
                    later.append((level, step))
        return steps, later, late

    # Unciones

    def _anoint_steps(self, current):
        """([(nivel, paso)], [pasos a largo plazo]): la de la build, antes o después según lo rara que sea, y unas baratas mientras tanto."""
        if not self.anoints:
            return [], []
        now, soon, late, waiting = self.me.level, [], [], None
        start = max(now, CAMPAIGN_END)  # antes no se puede ungir nada
        item = self.me.equipment.get("Amulet")
        fixed, worn = FIXED & set(item.flags) if item else set(), asked_anoints(item_lines(item), self.words)
        goals = [g for g in self.wanted_gear if g.slot == "Amulet"]
        jobs = [(g, a) for g in goals for a in g.anoints or (self.off_tree if g.item.end == MAX_LEVEL else [])]
        if not any(g.item.end == MAX_LEVEL for g in goals):  # la build no dice qué amuleto lleva
            jobs += [(None, a) for a in self.off_tree]
        for goal, anoint in jobs:
            mine = not goal or goal.owned  # ya lleva el amuleto en el que va
            if mine and anoint.node in {a.node for a in worn}:
                continue
            level = max(start, 0 if anoint.easy else self.lineage, goal.level if goal else 0)
            if goal and goal.item.end < MAX_LEVEL and (not anoint.easy or goal.item.end < level):
                continue  # no se gastan las caras en un amuleto que se va a cambiar
            hard = anoint.tier == 0 or bool(goal and goal.late)
            if not waiting and (hard or level > start or not mine):
                waiting = anoint, mine
            title = goal.unique or goal.rows and goal.rows[0] if goal else item and item.name
            step = self._anoint_step(f"anoint:{goal.item.start if goal else 0}:{anoint.node}", f"Amulet: anoint {anoint.name}",
                                     " · ".join(filter(None, (anoint.rarity, title and f"On {title}", goal and goal.item.until))), [anoint])
            step.late, step.rank = hard, min(anoint.tier, tier(goal.unique) if goal and goal.late else 3)
            if mine and fixed:
                step.lines.insert(0, (f"Your amulet is {' and '.join(sorted(fixed)).lower()}", "It can no longer be anointed: you need another copy"))
            elif mine and (lacking := self._anoint_harm(anoint)):
                step.lines.insert(0, self._lacking_line(lacking))
            if hard:
                step.level = level if level > now else 0
                late.append(step)
            else:
                soon.append((level, step))
        if waiting and not worn and not fixed:
            anoint, mine = waiting
            if not anoint.easy:
                taken = {*current, *self.final_tree, *(a.node for _, a in jobs)}
                options = cheap(anoint, self.words, taken, lambda a: not self._anoint_harm(a), CHEAP_ANOINTS)
                title = f"cheap anoint{'s' * (len(options) > 1)} until {anoint.name}"
                detail = f"{'Either one suits' if len(options) > 1 else 'It suits'} your build. Keep the rare Liquid Emotions for your final amulet"
            else:  # se puede poner también en el que se va a cambiar
                options = [anoint] if item and not mine and not self._anoint_harm(anoint) else []
                title, detail = f"anoint {anoint.name} for now", "Cheap enough to use on an amulet you will replace"
            if options:
                soon.insert(0, (start, self._anoint_step(f"anoint-now:{[a.node for a in options]}", f"Amulet: {title}", detail, options)))
        return soon, late

    @staticmethod
    def _anoint_step(key, title, detail, anoints):
        lines = []
        for anoint in anoints:
            rarest = [f"{name}: {where(name)}" for name in dict.fromkeys(anoint.emotions) if tier(name) < 2]
            lines.append((anoint.name, "\n".join((" · ".join(anoint.stats), f"In this order: {anoint.recipe}", *rarest))))
        return Step(key, title, detail, [*lines, ("Where to anoint", f"{PLACE}. A new anoint replaces the old one")])

    def _anoint_harm(self, anoint):
        """Los atributos que faltarían con esa unción en el amuleto que lleva ahora, en lugar de la que tenga."""
        item = self.me.equipment.get("Amulet")
        if not item:
            return {}
        lines = [line for line in item_lines(item) if not find_anoint(line)]
        return self.outfit.harm("Amulet", wear(item.name, *(slot_base("Amulet", item) or ("", "")), [*lines, f"Allocates {anoint.name}"]))

    @staticmethod
    def _rune_source(rune):
        if rune.grade:
            return ""
        return "Trial of Chaos" if "Soul Core" in rune.name else where(rune.name) if tier(rune.name) < 2 else ""

    def _craft(self, item_class, base, lines, exact):
        return _craft_once(item_class, base, tuple(lines), exact) if self.crafting else None

    @staticmethod
    def _compare(rows, current, met=()):
        """Lo que pide la build y, si la pieza actual ya tiene ese modificador, su valor."""
        mine = {}  # un híbrido y uno simple pueden dar lo mismo en dos líneas
        for line in (line for m in current.modifiers for line in m.lines) if current else ():
            mine.setdefault(template(line), []).append(line)
        return [(row, " · ".join(filter(None, (row in met and "Done", (form := template(without_mark(row))) in mine and f"Now: {' and '.join(mine[form])}"))))
                for row in rows]


def _listed_text(words):
    return f"{', '.join(words[:-1])} and {words[-1]}" if len(words) > 1 else words[0]


def _each(goals):
    """«75% each» o, si no son iguales, cada uno con su nombre."""
    if len(set(goals.values())) == 1:
        return f"{next(iter(goals.values()))}% each"
    return _listed_text([f"{value}% {name}" for name, value in goals.items()])


def _losing(lost):
    return [(f"You would lose {_listed_text(lost)}", "There is no room for it here. Make up for it in another piece before swapping.")] if lost else []


def _listed(lacking):
    return " and ".join(f"+{amount:.0f} {attribute}" for attribute, amount in lacking.items() if attribute != "grip")


def unnumbered(row):
    """Una línea de una lista numerada, sin su número."""
    head, dot, rest = row.partition(". ")
    return rest if dot and head.isdigit() else row


_WARNINGS = "First get", "Later you will need", "Do not equip"


def _red(text):
    """Resaltado con el formato de texto del planificador del juego."""
    return f"<red>{{{text}}}"


def _build_line(step, done=frozenset()):
    """Un paso en la descripción del .build, con lo que el planificador no puede dibujar: qué se devuelve, sin lo ya devuelto, y qué se cambia."""
    kind = step.key.partition(":")[0]
    if kind in ("out", "ascend-clear", "ascend-out") and step.lines:
        keys = step.parts if len(step.parts) == len(step.lines) else [""] * len(step.lines)
        names = [name for (name, _), key in zip(step.lines, keys) if key not in done]
        return f"{step.title}: {', '.join(n if names.count(n) == 1 else f'{n} ×{names.count(n)}' for n in dict.fromkeys(names))}"
    if kind == "swap":
        places = [place for _, place in step.lines if place]
        return ": ".join(filter(None, (step.title, ", ".join(dict.fromkeys(places)))))
    return step.title


def plan_build(plan, data, lineage=CAMPAIGN_END, focus=None, only_next=False):
    """Contenido de un único .build con todas las fases, para seguirlas en el planificador del juego.

    El formato separa por nivel del personaje. Lo que se hace a un mismo nivel solo se distingue por su nota: fase, paso y qué hacer.
    Lo que hay que devolver ya no se puede dibujar: va en la descripción.
    Con «focus» enseña a este nivel solo la fase por la que va: lo hecho ya no lleva nota, y lo pospuesto y lo de las fases siguientes
    espera al menos al próximo nivel, para que siga estando si se sube sin poner al día el archivo.
    Con «only_next», del árbol solo lleva lo que toca hacer: el planificador enciende igual lo que ya se tiene, y no se distinguiría.
    """
    tree = load_tree()
    now = plan.level
    split = _split_sets(plan)
    passives, steps, summary, stand_ins, extra = [], {}, [], [], {}
    marks = {}  # (id() del elemento de la build o None, clave de lo que se marca) -> _Mark
    done = focus.done if focus else frozenset()

    def waits(mark):
        """Si no es de la fase por la que va, aunque ya tenga el nivel."""
        return bool(focus) and mark.key not in done and (mark.key in focus.postponed or mark.phase > focus.phase and mark.key not in focus.open)

    def starts(mark):
        """El nivel desde el que se enseña."""
        return now if mark.key in done else max(mark.level, now + 1) if waits(mark) else mark.level

    def when(mark):
        if waits(mark):
            if mark.key in focus.postponed:
                return "later, you postponed it"
            if mark.level <= now:
                return f"after phase {mark.phase - 1}"
        return "now" if mark.level <= now else f"at level {mark.level}"

    def todo(mark, verb):
        if mark.key in done:
            return ""
        if not focus:
            return f"{mark.place}: {verb} {when(mark)}"
        if mark.key.startswith(("gear:", "stand-in:", "kept:")) and mark.phase > focus.phase and mark.key in focus.open:
            return f"AT YOUR LEVEL: {verb} when you can\n{_segment(plan, mark.phase)}"
        # Primero la orden; su sitio en el plan, al final.
        start = ("LATER, you postponed it" if mark.key in focus.postponed else "LATER, not yet" if waits(mark) and mark.level <= now else
                 "DO NOW" if mark.level <= now else f"AT LEVEL {mark.level}")
        return f"{start}: {verb}\n{_segment(plan, mark.phase)}"

    def add(node, weapon_set, start, end, note, placed=False):  # placed: si la nota ya dice el conjunto de armas
        info = tree.nodes[node]
        if not info.id or weapon_set > 2 or end < start:  # el formato solo admite dos conjuntos de armas
            return
        entry = {"id": info.id}
        if weapon_set:
            entry["weapon_set"] = weapon_set
        if start > now or end < MAX_LEVEL:
            entry["level_interval"] = [start if start > now else 1, end]
        chosen = f"Choose {plan.choices[node]}" if node in plan.choices and f"take:{node}:{weapon_set}" not in done else ""
        if node in plan.swaps:
            swap = marks.get((None, f"swap:{node}:{plan.swaps[node]}"))
            if not swap or swap.key not in done:
                chosen = _red(f"DO NOW: CHANGE its attribute to {plan.swaps[node]}" if focus and not (swap and waits(swap)) else
                              f"Change its attribute to {plan.swaps[node]} {when(swap) if swap else 'now'}")
            if swap and swap.key not in done:
                chosen += f"\nCosts about {_gold(tree.respec[now - 1] // 2)} gold"
        where = split and not info.ascendancy and (weapon_set or note or chosen) and not placed and _set_name(weapon_set)
        if text := "\n".join(filter(None, (note, chosen, where, _authored(authored.get((node, weapon_set)))))):
            entry["additional_text"] = text
        passives.append(entry)

    authored = {}
    for entry in data.get("passives", []):
        if (node := tree.by_id.get(entry["id"])) is not None:
            authored[node, entry.get("weapon_set") or 0] = field_text(entry, "additional_text")
    held = "Not in the build: keep it while your gear needs it"
    taken = {node: (weapon_set, now, held if node in plan.held else "") for node, weapon_set in plan.passives.items()}
    ascended = [(node, now, "") for node in plan.ascended]
    lasting = {}  # hueco -> hasta cuándo dura su última pieza provisional, la que espera a la de la build
    for step in (step for phase in plan.phases for step in phase.steps if step.until and step.entry):
        lasting[step.slot] = max(lasting.get(step.slot, 0), step.until)
    finals = {}  # hueco -> _Mark de la primera pieza de la build que va en él
    for number, phase in enumerate(plan.phases, 1):
        for position, step in enumerate(phase.steps, 1):
            if step.slot and step.entry and not step.until:
                finals.setdefault(step.slot, _Mark(number, f"Phase {number}, step {position}", step.key, step.level or now))
    for number, phase in enumerate(plan.phases, 1):
        moved = {node: old for step in phase.steps for node, old in step.moved.items()}
        reached, returned_at = {}, {}  # pasiva -> (su _Mark, hacia dónde va); pasiva -> su _Mark
        for position, step in enumerate(phase.steps, 1):
            for raw in step.parts or [step.key]:
                key = raw.partition("#")[0]
                mark = _Mark(number, f"Phase {number}, step {position}", raw, max(now, step.level))
                marks.setdefault((id(step.entry) if step.entry else None, key), mark)
                if key.startswith("take:"):
                    goal = step.goal
                    node = int(key.split(":")[1])
                    reached[node] = mark, goal and tree.nodes[node].name != goal and f"On the way to {goal}"
                elif key.startswith("give:"):
                    returned_at[int(key.split(":")[1])] = mark
        for move in phase.moves:
            loose = _Mark(number, f"Phase {number}", "", move.level)
            for node in (*move.removed, *(n for n in move.added if n in taken)):
                if node in taken:
                    weapon_set, start, note = taken.pop(node)
                    if node in move.removed:
                        mark = returned_at.get(node, loose)
                    else:
                        mark = reached.get(node, (loose,))[0]
                    mark = _Mark(number, mark.place, mark.key, move.level)
                    # Lo que se devuelve ahora no se muestra; lo que se devuelve después, hasta ese nivel.
                    if starts(mark) > now:
                        leave = f"{when(mark)} (phase {number})" if move.level > now else when(mark)
                        leave = _red(f"Refund it {leave}") if node in move.removed else _red(f"Move it to {_set_name(move.added[node]).partition(':')[0]} {leave}: refund it and take it again")
                        leave += f"\nCosts about {_gold(tree.respec[move.level - 1])} gold"
                        add(node, weapon_set, start, starts(mark) - 1, "\n".join(filter(None, (note, leave))))
            for node, weapon_set in move.added.items():
                mark, way = reached.get(node, (loose, ""))
                mark = _Mark(number, mark.place, mark.key, move.since.get(node, move.level))
                verb = f"refund it from {_set_name(moved[node]).partition(':')[0]} and take it again" if node in moved else "take it"
                price = node in moved and mark.key not in done and f"Costs about {_gold(tree.respec[move.level - 1])} gold"
                taken[node] = weapon_set, starts(mark), "\n".join(filter(None, (todo(mark, verb), price, mark.key not in done and way, node in plan.held and held)))
        for position, step in enumerate(phase.steps, 1):
            place = f"Phase {number}, step {position}"
            mark = _Mark(number, place, step.key, step.level or now)
            for node in step.ascending:
                point = _Mark(number, place, reached[node][0].key if node in reached else step.key, step.level or now)
                ascended.append((node, starts(point), todo(point, "take it")))
            if step.options and not (focus and step.key in focus.spare):
                extra.setdefault(id(step.instead), []).append(f"Meanwhile, any of these: {', '.join(step.options)}")
            if step.entry and step.source and step.key not in done:
                extra.setdefault(id(step.entry), []).append(f"Where to find it: {step.source}")
            if step.until and step.entry:
                final, until = finals.get(step.slot), step.until
                if focus and final and step.until == lasting[step.slot]:  # mientras la definitiva sea de otra fase, su hueco es de la provisional
                    until = 0 if step.key in focus.spare else max(until, starts(final) - 1)
                # Si la definitiva ya se puede llevar, solo cabe una de las dos.
                if until >= max(starts(mark), step.level) and (until > now or focus and final and waits(final)):
                    until_when = f"until phase {final.phase}" if until > step.until else f"until level {until}"
                    stand_ins.append((step.slot, starts(mark), step.entry | {"level_interval": [starts(mark) if starts(mark) > now else step.level or 1, until], "additional_text": "\n".join(filter(None,
                        (step.title.partition(": ")[2][:1].upper() + step.title.partition(": ")[2][1:], *(text for text, _ in step.lines),
                         step.key not in done and f"{place}: {until_when}")))}))
            elif step.entry:
                verb = "" if step.slot else f"{step.title} "
                if focus and step.key.startswith("skill:"):
                    verb = "get this gem" if step.title.startswith("Get ") else "; ".join(f"{word.lower()} {names}" for word, names in orders(step, done))
                # Una habilidad que solo hay que ajustar, o con algo ya engarzado, ya la tiene.
                here = not step.slot and (not step.title.startswith("Get ") or any(key in done for key in step.parts))
                steps[id(step.entry)] = _Mark(number, place, step.key, step.level or now), todo(mark, verb.strip() or "get it"), waits(mark) and not here
                if step.slot and step.key not in done:
                    extra.setdefault(id(step.entry), []).extend(_red(text) for text, _ in step.lines if text.startswith(_WARNINGS))
                elif not focus and (drop := [text.removeprefix("Remove ") for text, _ in step.lines if text.startswith("Remove ") and f"drop:{gem_name(step.entry.get('id', ''))}:{text.removeprefix('Remove ')}" not in done]):
                    extra.setdefault(id(step.entry), []).append(f"Take out {_listed_text(drop)}")
        summary += _phase_lines(number, phase, now, split)
    if only_next and focus:
        passives.clear()
        for node, weapon_set, start, note in _next_passives(plan, focus):
            add(node, weapon_set, start, MAX_LEVEL, note, True)
        for node in plan.swaps:
            if f"swap:{node}:{plan.swaps[node]}" not in focus.done | focus.postponed and node in plan.passives:
                add(node, plan.passives[node], now, MAX_LEVEL, "")
        for node, start, note in ascended:
            if note:
                add(node, 0, start, MAX_LEVEL, note)
        drawn = {}  # una pasiva que se devuelve y se vuelve a coger en otro conjunto solo se dibuja una vez, con las dos órdenes
        for entry in passives:
            first = drawn.setdefault(entry["id"], entry)
            if first is not entry and (again := entry.get("additional_text", "").partition("\n")[0]):
                first["additional_text"] = f"{first.get('additional_text', '')}\nThen, {again}".lstrip()
        passives[:] = drawn.values()
    else:
        for node, (weapon_set, start, note) in taken.items():
            add(node, weapon_set, start, MAX_LEVEL, note)
        for node, start, note in ascended:
            add(node, 0, start, MAX_LEVEL, note)

    def find(entry, key):
        return marks.get((id(entry), key)) or marks.get((None, key))

    def mark_note(entry, key, verb):
        mark = find(entry, key)
        return todo(mark, verb) if mark else ""

    def delayed(entry, key):
        """El nivel desde el que se enseña algo que no es de la fase por la que va, o 0."""
        mark = find(entry, key)
        return starts(mark) if mark and waits(mark) else 0

    def fitted(item):
        """Las runas y la unción que el plan pone en esa pieza de la build."""
        slot = SLOTS.get((item.entry.get("inventory_id"), item.entry.get("slot_x") or 0))
        found = []
        for _, key in marks:
            for start in (f"rune:{slot}:{item.start}:", f"anoint:{item.start}:" if slot == "Amulet" else None):
                if start and key.startswith(start):
                    rest = key.removeprefix(start)
                    name = tree.nodes[int(rest)].name if key.startswith("anoint:") else rest
                    found.append(mark_note(None, key, f"{'anoint' if key.startswith('anoint:') else 'add'} {name}"))
        return found

    replaced = {slot: entry for slot, start, entry in stand_ins if start <= now}  # huecos que ahora son de una provisional
    offered = {id(step.instead): step for number, phase in enumerate(plan.phases, 1) for step in phase.steps
               if focus and step.options and step.key not in focus.postponed | focus.spare and (number <= focus.phase or step.key in focus.open) and step.level <= now}
    for name, step in offered.items():
        if step.slot in replaced:
            replaced[step.slot]["additional_text"] += f"\nOr any of these: {', '.join(step.options)}"
        elif name in steps and steps[name][0].level > now:  # sin pieza provisional, el hueco se quedaría vacío hasta la definitiva
            end = min([steps[name][0].level, *(start for slot, start, _ in stand_ins if slot == step.slot)]) - 1
            stand_ins.append((step.slot, now, {k: step.instead[k] for k in ("inventory_id", "slot_x", "slot_y") if k in step.instead} | {
                "unique_name": step.options[0], "level_interval": [1, end],
                "additional_text": f"Until you get {step.instead['unique_name']}, any of these: {', '.join(step.options)}"}))

    def noted(item):
        """El elemento con su nota y su nivel, o None si el plan llega a él más tarde de lo que la build lo usa."""
        entry = dict(item.entry)
        mark, label, late = steps.get(id(item.entry), (None, "", False))
        # Si la fase por la que va propone algo parecido, se ve ya: sus opciones van en la nota de la definitiva.
        late = late and (id(item.entry) not in offered or offered[id(item.entry)].slot in replaced)
        level = starts(mark) if mark and (late or mark.key in done) else mark.level if mark else 0
        if late and level > item.end:
            return None
        if notes := list(filter(None, (*extra.get(id(item.entry), ()), label))) if mark else []:
            entry["additional_text"] = "\n".join(filter(None, (*reversed(notes), _authored(field_text(entry, "additional_text")))))
        if "inventory_id" in entry and (more := list(filter(None, fitted(item)))):
            entry["additional_text"] = "\n".join(filter(None, (field_text(entry, "additional_text"), *more)))
        if max(level, item.start) > now:
            entry["level_interval"] = [min(max(level, item.start), item.end), item.end]
        if "support_skills" in entry:
            entry["support_skills"] = supports(item.entry)
        return entry

    def supports(owner):
        """Cada una con su paso. Las gemas de linaje, desde el nivel al que se dejan; antes, una más fácil de su familia."""
        entries, skill = owner["support_skills"], gem_name(owner["id"])
        found, names = [], {gem_name(e["id"]) for e in entries}
        for support in wanted_entries(entries, now):
            gem, opens = find_gem(support.entry["id"]), plan.sockets.get(id(support.entry), 0)
            title = gem_name(support.entry["id"])
            plain = not gem or gem.kind != "l"
            if plain:
                opens = max(opens, delayed(owner, f"gem:{skill}:{title}"))
            if opens > support.end:  # la build deja de usarla antes de que haya hueco
                continue
            start = max(support.start, opens)
            entry = dict(support.entry)
            if opens > max(now, support.start):
                entry["level_interval"] = [opens, support.end]
            if plain:
                if note := mark_note(owner, f"gem:{skill}:{title}", "add it"):
                    entry["additional_text"] = "\n".join(filter(None, (note, _authored(field_text(support.entry, "additional_text")))))
                found.append(entry)
                continue
            key = f"lineage:{skill}:{gem.name}"
            wanted = find(owner, key)
            if wanted and wanted.key in done:
                found.append(entry)
                continue
            easier = next((g for g in reversed(simpler_supports(gem)) if g.name not in names), None)
            since = max(lineage, delayed(owner, key) if easier else 0)
            note = f"Lineage gem: get it last.{f' Meanwhile: {easier.name}.' if easier else ''} Where to find it: {where(gem.name)}"
            entry["additional_text"] = "\n".join(filter(None, (mark_note(owner, key, "get it"), note, _authored(field_text(support.entry, "additional_text")))))
            split = max(now, start) < since and (since <= support.end or since > lineage)
            if not split or since <= support.end:
                found.append(entry)
            if split:
                entry["level_interval"] = [since, support.end]
                if easier:
                    other = f"gem:{skill}:{easier.name}"
                    first = max(1, start, delayed(owner, other))
                    if first < since:
                        found.append({"id": easier.id, "level_interval": [first, min(since - 1, support.end)],
                                      "additional_text": "\n".join(filter(None, (f"Until you get {gem.name}", mark_note(owner, other, "add it"))))})
        return found

    if focus and plan.phases:
        text = _now_text(plan, focus, only_next)
    else:
        text = [f"THIS FILE COVERS: the whole plan, from level {now} to {MAX_LEVEL}, in {len(plan.phases)} phases. It does not change as you go.",
                "Each passive, gem and item says its phase and step. If it does not, you already have it.",
                *_sets_text(plan, plan.phases[-1].passives if plan.phases else plan.passives, "the final tree"), *summary]
    result = {"name": f"{data['name']}{PLAN_SUFFIX}", "description": "\n".join((f"{PLAN_MARK} for level {now}.", *text, *meta_lines(read_metas(data)))),
              "passives": sorted(passives, key=lambda p: p["id"])}
    if plan.ascendancy:
        result["ascendancy"] = plan.ascendancy
    for key in ("skills", "inventory_slots"):
        result[key] = [entry for item in wanted_entries(data.get(key, []), now) if (entry := noted(item))]
    result["inventory_slots"] += [entry for _, _, entry in stand_ins]
    return result


def _authored(text):
    """La nota del autor de la build, para que no se confunda con lo que pide el plan."""
    return f"Build note: {text}" if text else ""


def _split_sets(plan):
    """Si el árbol reparte pasivas entre conjuntos de armas en algún momento. Si no, no hace falta nombrarlos."""
    return any(any(tree.values()) for tree in (plan.passives, *(phase.passives for phase in plan.phases)))


def _set_name(weapon_set):
    return f"WEAPON SET {weapon_set}" if weapon_set else "SHARED: works with every weapon set"


def _sets_text(plan, passives, when):
    """Qué pasivas lleva cada conjunto de armas en ese árbol: primero las notables."""
    if not _split_sets(plan):
        return []
    tree, lines = load_tree(), ["", f"WEAPON SETS in {when}"]
    for number, slots in enumerate((("Weapon 1", "Weapon 2"), ("Weapon 1 Swap", "Weapon 2 Swap"), ("Weapon 1 Set 3", "Weapon 2 Set 3")), 1):
        nodes = [n for n, s in passives.items() if s == number]
        if not nodes:
            continue
        weapons = " and ".join(plan.targets[slot].title for slot in slots if slot in plan.targets and plan.targets[slot].title)
        # Las notables, primero.
        names = sorted((tree.nodes[n].name for n in nodes), key=lambda name: (not any(tree.nodes[n].is_goal and tree.nodes[n].name == name for n in nodes), name))
        lines.append(f"Weapon set {number}{f', {weapons}' if weapons else ''} ({_count(len(nodes), 'passive', 'passives')}): "
                     + ", ".join(n if names.count(n) == 1 else f"{n} ×{names.count(n)}" for n in dict.fromkeys(names))
                     + (". The planner cannot draw this set" if number == 3 else ""))
    if len(lines) == 2:
        lines.append("None: every passive is shared")
    else:
        lines.append("The rest are shared: they work with every weapon set.")
    return [*lines, ""]


def _set_orders(step, done):
    """Un cambio del árbol, con lo que se devuelve y se asigna separado por conjunto de armas."""
    found = {}
    for (title, _), key in zip(step.lines, step.parts):
        verb, _, name = title.partition(" ")
        if key not in done:
            weapon_set = int(key.partition("#")[0].split(":")[2])
            found.setdefault((verb, weapon_set), []).append(re.sub(r" \(weapon set \d\)|(?<= \()weapon set \d, ", "", name))
    groups = [f"{verb} {'from' if verb == 'Refund' else 'for'} {f'WEAPON SET {s}' if s else 'SHARED'}: "
              + ", ".join(n if names.count(n) == 1 else f"{n} ×{names.count(n)}" for n in dict.fromkeys(names))
              for (verb, s), names in found.items()]
    return "; ".join(text if not i else text[0].lower() + text[1:] for i, text in enumerate(groups))


def _instruction(step, done, split=False):
    """Un paso en una línea, con todo lo que hay que hacer y el oro que cuesta. «split»: si el árbol usa conjuntos de armas."""
    if split and step.key.startswith("in:") and (text := _set_orders(step, done)):
        text += f", towards {step.goal}" if step.goal and step.goal not in text else ""
    else:
        text = _order_line(step, done)
    return ". ".join([text, *gold_text(step, done).splitlines()])


def _order_line(step, done):
    """Lo que hay que hacer en un paso, en una línea."""
    found = orders(step, done)
    if not found:
        return _build_line(step, done)
    text = "; ".join(f"{verb} {names}" if not i else f"{verb.lower()} {names}" for i, (verb, names) in enumerate(found))
    if step.key.startswith("in:"):
        return f"{text}{f', towards {step.goal}' if step.goal and step.goal not in text else ''}"
    if len(found) == 1 and found[0][0] in ("Runes", "Change"):
        text = found[0][1]
    if step.key.startswith("skill:"):
        name = step.title.removeprefix("Adjust ")
        return f"{name}: {text}" if name != step.title else f"{step.title} {text[0].lower()}{text[1:]}"
    return f"{step.title}: {text}"


def _segment(plan, number):
    """A qué tramo del plan pertenece algo."""
    return f"Phase {number} of {len(plan.phases)}: {plan.phases[number - 1].title}"


def _now_text(plan, focus, only_next):
    """La descripción del .build que sigue al personaje: qué hacer ahora, en los próximos niveles y después."""
    by_key = {step.key: step for phase in plan.phases for step in phase.steps}
    if len(focus.finished) >= len(plan.phases):
        return ["You have done every phase."]
    last = max((level for level, _ in focus.ahead), default=plan.level)
    span = f"level {plan.level}, where you are, and what to add up to level {last}" if last > plan.level else f"level {plan.level}, where you are"
    tree = next((number for number, phase in enumerate(plan.phases, 1) if any(step.key in focus.tree for step in phase.steps)), 0)
    split = _split_sets(plan)
    lines = [f"YOU ARE IN: {_segment(plan, focus.phase)}", f"THIS FILE COVERS: {span}. It is not the final build: it moves on with you."]
    if only_next:
        lines.append(f"ITS TREE SHOWS: only the next change, from {_segment(plan, tree)}" if tree else "ITS TREE SHOWS: nothing to change for now")
    else:
        lines.append(f"ITS TREE SHOWS: your passives as they should be in {_segment(plan, focus.phase)}")
    left = [sum(gold_left(step, focus.done) for step in phase.steps) for phase in plan.phases]
    if any(left):
        here = left[focus.phase - 1]
        lines.append(f"GOLD: about {_gold(sum(left))} left to spend in the whole plan{f', {_gold(here)} of it in this phase' if here else ''}")
    # Las pasivas no esperan a su fase: se enseña adónde se llega con todos los cambios de este nivel.
    tree_now = next((phase.passives for phase in reversed(plan.phases) if phase.level <= plan.level), plan.passives)
    lines += _sets_text(plan, tree_now, f"your tree at level {plan.level}, with every change done")[:-1]
    groups = {"PASSIVES": [], "GEMS": [], "GEAR AND THE REST": []}
    for key in focus.now:
        kind = key.partition(":")[0]
        groups["PASSIVES" if kind in ("in", "swap", "option", "trial") or kind.startswith("ascend") else
               "GEMS" if kind in ("skill", "sockets", "lineage", "gem-attributes", "unused") else "GEAR AND THE REST"].append(_instruction(by_key[key], focus.done, split))
    for title, some in groups.items():
        if some:
            lines += ["", f"DO NOW: {title}", *(f"{number}. {text}" for number, text in enumerate(some, 1))]
    if not focus.now:
        lines += ["", f"Nothing else to do at level {plan.level}."]
    if focus.ahead:
        lines += ["", "NEXT LEVELS"]
        for level, found in focus.ahead:
            things = [_instruction(step, focus.done | set(step.parts) - set(some), split) for _, step, some in found]
            lines.append(f"Level {level}: {'. '.join(things)}")
    lines += ["", "HOW TO READ THE TREE"]
    lines += ["Only what to do next is lit.", "Lit and you do not have it: take it.", "Lit and you already have it: refund it or change it. Its note says which."] if only_next else [
        "It shows the tree of the phase you are in. Each note says what to do. No note, or only its weapon set: you already have it."]
    lines.append("Tick what you do in PathCompanion and this file moves on to the next thing.")
    later = [phase.title for number, phase in enumerate(plan.phases, 1) if number > focus.phase and number not in focus.finished]
    return [*lines, *(("", f"AFTER THAT: {', '.join(dict.fromkeys(re.sub(r' [(][0-9]+ of [0-9]+[)]', '', t) for t in later))}") if later else ()), ""]


def _next_passives(plan, focus):
    """[(pasiva, conjunto, nivel desde el que se enseña, nota)]: el siguiente cambio del árbol y, si no queda nada por reasignar, un punto por nivel."""
    now, found, split = plan.level, [], _split_sets(plan)
    hidden = focus.done | focus.postponed
    phases = {step.key: number for number, phase in enumerate(plan.phases, 1) for step in phase.steps}
    left = [(step, key) for phase in plan.phases for step in phase.steps if step.key.startswith("in:") for key in step.parts if key not in hidden]
    first = [(step, key) for step, key in left if step.key in focus.tree]
    # Con cambios pendientes, el árbol de los siguientes niveles aún no se sostiene.
    later = [] if any(step.first <= now for step, _ in left) else [one for one in left if one[0].key not in focus.tree]
    for step, key in first + later:
        level = step.when[step.parts.index(key)]
        kind, node, weapon_set = key.partition("#")[0].split(":")
        start = f"AT LEVEL {level}" if level > now else "DO NOW"
        turn = [k for s, k in first if s is step].index(key) + 1 if step.key in focus.tree else 0
        order = f" ({turn} of {sum(s is step for s, _ in first)})" if turn and level <= now and len(step.parts) > 1 else ""
        away = step.goal and load_tree().nodes[int(node)].name != step.goal
        where = f" {'from' if kind == 'give' else 'for'} WEAPON SET {weapon_set}" if weapon_set != "0" else f" ({_set_name(0)})" if split else ""
        if kind == "give":
            taken = next((names for verb, names in orders(step, focus.done) if verb == "Take"), "")
            note = _red(f"{start}{order}: REFUND this passive{where}") + f"\nIts point goes to: {step.goal or taken}" + (
                f"\nCosts about {_gold(step.costs[step.parts.index(key)])} gold")
        elif int(node) in step.moved:
            old = _set_name(step.moved[int(node)]).partition(":")[0]
            note = (_red(f"{start}{order}: MOVE this passive from {old} to {_set_name(int(weapon_set)).partition(':')[0]}") + "\nRefund it and take it again"
                    + f"\nCosts about {_gold(step.costs[step.parts.index(key)])} gold")
        else:
            note = f"{start}{order}: TAKE this passive{where}" + (f"\nIt leads to {step.goal}" if away else "")
        note += f"\n{_segment(plan, phases[step.key])}"
        found.append((int(node), int(weapon_set), level if (step, key) in later and level > now else now, note))
    return found


def _phase_lines(number, phase, now, split=False):
    """Una fase en la descripción del .build que enseña el plan entero: resumida o, si es de ahora, paso a paso."""
    label, level = f"Phase {number}: {phase.title}", phase.level
    returned = sum(len(m.removed) for m in phase.moves)
    details = [not phase.title.startswith("Level") and f"level {level}", returned and f"refund {_count(returned, 'passive', 'passives')}", phase.gold and f"about {_gold(phase.gold)} gold"]
    details = ", ".join(filter(None, details))
    lines = [f"{label} ({details})" if details else label]
    if level <= now:  # lo de ahora, paso a paso; lo demás lo dice cada elemento
        lines += [f"  {position}. {_instruction(step, frozenset(), split)}" for position, step in enumerate(phase.steps, 1)]
    return lines
