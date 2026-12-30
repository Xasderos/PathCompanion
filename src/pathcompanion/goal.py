"""El plan de cada personaje hacia una build, compartido por la ventana y los paneles: solo se rehace si cambia algo."""
from dataclasses import dataclass
from pathlib import Path

from pathcompanion import equipment, lootfilter, progress, sync
from pathcompanion.builds import BuildError, Library, default_folder, field_text
from pathcompanion.craft import craft
from pathcompanion.damage import weapon_placements
from pathcompanion.item import Item
from pathcompanion.kept import View, place
from pathcompanion.links import Rules
from pathcompanion.market import Prices
from pathcompanion.moment import advise
from pathcompanion.plan import PLAN_MARK, PLAN_SUFFIX, Plan, make_plan, plan_build
from pathcompanion.pob import Build
from pathcompanion.settings import load_folder, load_settings
from pathcompanion.verdict import outfit_now, same_piece, wear_checks

OPTIONS = ("phase_points", "resist_goal", "lineage_level", "stand_ins", "crafting", "gear_match", "hard_uniques", "unique_options", "plan_runes", "plan_anoints",
           "third_socket", "fourth_socket", "fifth_socket", "main_gems", "gem_level", "early_tree", "keep_stats")


def price_recipe(market, recipe, done):
    """Llama a done(receta, origen de los precios): la más barata o, si no hay precios, la misma con el motivo. Devuelve False si está desactivado."""
    def arrived(prices):
        if isinstance(prices, Prices):
            done(craft(*recipe.request, prices=prices), prices.source)
        else:
            done(recipe, prices)

    return market.materials(arrived)


def grouped(builds, links, goal=""):
    """[(build, [(su plan guardado, si se pone al día)])], para no enseñar un plan como si fuera otra build.

    «links» es equipment.load_plan_files. Los planes de versiones anteriores se reconocen por su nombre y su descripción.
    El plan que no se sabe de qué build es, o que se ha elegido como objetivo, sigue por su cuenta.
    """
    files = {b.path.name for b in builds}
    named = {}
    for build in builds:
        if build.data:
            named.setdefault(build.data["name"], build.path.name)
    owners = {}
    for build in builds:
        file = build.path.name
        owner, follows = links.get(file, ("", False))
        if owner not in files and build.data and field_text(build.data, "description").startswith(PLAN_MARK) and build.data["name"].endswith(PLAN_SUFFIX):
            owner = named.get(build.data["name"].removesuffix(PLAN_SUFFIX), "")
        if owner in files and owner != file and file != goal:
            owners[file] = owner, follows
    # El plan de un plan se queda por su cuenta: su build no tiene fila en la que salir.
    owners = {file: found for file, found in owners.items() if found[0] not in owners}
    plans = {}
    for build in builds:
        if build.path.name in owners:
            owner, follows = owners[build.path.name]
            plans.setdefault(owner, []).append((build, follows))
    return [(b, plans.get(b.path.name, [])) for b in builds if b.path.name not in owners]


def find_kept(kept, item, raw):
    """El texto con el que ya se guardó ese objeto, aunque se copiara de otra forma, o ""."""
    return raw if raw in kept else next((text for text, other in kept.items() if same_piece(item, other)), "")


@dataclass
class Found:
    character: str
    plan: Plan
    checks: set[str]  # lo marcado (progress.keys); copia: marcar en un sitio no cambia lo que otro cree estar mostrando
    data: dict
    build: str  # nombre del archivo
    me: Build
    settings: dict
    quests: int | None
    kept: dict[str, Item]  # objetos guardados para el plan
    doubts: set[str]  # lo marcado que el personaje, puesto al día después, sigue sin tener
    postponed: set[str]  # lo que el usuario ha dejado para más adelante (progress.keys)
    news: list[str]  # lo conseguido desde que el usuario lo dio por visto

    def overview(self):
        return progress.read(self.plan, self.checks, self.postponed, self.settings["plan_ahead"])

    def same(self, other):
        """Si enseñan lo mismo."""
        return other and self.plan is other.plan and self.settings["plan_ahead"] == other.settings["plan_ahead"] and (self.build, self.checks, self.doubts, self.postponed, self.news) == (
            other.build, other.checks, other.doubts, other.postponed, other.news)

    def file_data(self):
        """El contenido del .build del plan: por la fase en la que va o, según los ajustes, entero."""
        focus = progress.focus(self.plan, self.checks, self.postponed, self.settings["plan_ahead"]) if self.settings["plan_follow"] else None
        return plan_build(self.plan, self.data, self.settings["lineage_level"], focus, bool(self.settings["plan_only_next"]))

    def place(self, item, raw):
        """(dónde encaja en el plan junto a los guardados, si ya lo está)"""
        known = find_kept(self.kept, item, raw)
        view = View(self.plan.targets, self.plan.outfit, self.plan.skills)
        fits = place(self.kept | {known or raw: item}, self.me, view, self.settings["resist_goal"], self.quests)
        return next(f for f in fits if f.raw == (known or raw)), bool(known)

    def judge(self, item):
        """[Verdict] por hueco: si compensa llevarlo y en qué momento del plan."""
        return advise(item, self.me, self.plan, self.settings["resist_goal"], self.quests)


class Plans:
    def __init__(self, open_db):
        self._open_db = open_db
        self._made = {}  # (personaje, build) -> (de qué ha salido, plan, lo conseguido)

    def _database(self, work):
        db = self._open_db()
        try:
            return work(db)
        finally:
            db.close()

    def goal(self):
        """Archivo de la build que el personaje activo tiene como objetivo, o ""."""
        def read(db):
            character = equipment.active_character(db)
            return equipment.load_goal(db, character) if character else ""

        return self._database(read)

    def load(self, build="", character=None):
        """El plan hacia ese archivo o, sin él, hacia el objetivo. Lanza BuildError con el motivo si no se puede."""
        def read(db):
            active = character or equipment.active_character(db)
            if not active:
                raise BuildError("Add your character in the PathCompanion window first.")
            name = build or equipment.load_goal(db, active)
            if not name:
                raise BuildError("No goal chosen. Open “Builds” in PathCompanion and press the star of a build.")
            sync.refresh(db, active)
            return (active, name, load_folder(db) or default_folder(), load_settings(db), *equipment.load_character(db, active),
                    equipment.load_quest_points(db, active), equipment.load_checks(db, active, name), equipment.load_direct(db, active, name), equipment.load_kept(db, active), equipment.load_stamps(db, active),
                    equipment.load_postponed(db, active, name))

        active, name, folder, settings, title, me, quests, checks, direct, kept, stamps, postponed = self._database(read)
        if not folder:
            raise BuildError("Choose the builds folder first.")
        library = Library(folder)
        path = library.folder / name
        if not path.exists():
            raise BuildError(f"“{Path(name).stem}” is no longer in the builds folder. Choose another one in “Builds”.")
        data = library.load(path).data
        kept = kept if settings["kept_items"] else {}
        points, *others = (settings[key] for key in OPTIONS)
        *basic, hard, options, runes, anoints, third, fourth, fifth, main, gem_level, early, keep = others
        source = me, points, others, quests, data, direct, kept
        made = self._made.get((active, name))
        if not made or made[0] != source:
            plan = make_plan(me, data, points, quests, *basic, direct=direct, kept=kept, hard_uniques=hard, options=options, runes=bool(runes),
                             anoints=bool(anoints), sockets=Rules(third, fourth, fifth, main), gem_level=gem_level, early_tree=bool(early), keep_stats=bool(keep))
            made = self._made[active, name] = source, plan, self._database(lambda db: self._settle(db, active, name, plan, me, checks, postponed, stamps))
        data = made[0][4]  # el mismo del que salió el plan, que reconoce cada elemento de la build por su id()
        doubts = {key for key, stamp in checks.items() if stamp and progress.stamp(key, stamps) != stamp}
        return Found(title, made[1], set(checks), data, name, me, settings, quests, kept, doubts, postponed, list(made[2]))

    @staticmethod
    def _settle(db, active, name, plan, me, checks, postponed, stamps):
        """Pone al día las marcas y lo pospuesto («checks» y «postponed», que cambian) con un plan recién hecho y devuelve lo conseguido."""
        steps = [step for phase in plan.phases for step in phase.steps]
        pending = {key for step in steps for key in progress.keys(step)}
        # Las marcas de versiones anteriores eran de pasos enteros. Las que no tienen huella valen por lo que lleva ahora.
        whole = {key for step in steps if step.key in checks for key in progress.keys(step)}
        known = {key: progress.stamp(key, stamps) for key in whole | (checks.keys() & pending) if not checks.get(key)}
        # Una marca de un paso que ya no está en el plan no debe valer si vuelve a aparecer.
        gone = checks.keys() - pending
        db.execute("BEGIN IMMEDIATE")
        try:
            equipment.save_checks(db, active, name, known, known)
            equipment.save_checks(db, active, name, gone)
            for key in gone:
                del checks[key]
            equipment.save_postponed(db, active, name, postponed - pending, False)
            postponed &= pending
            checks |= known
            seen = equipment.load_seen(db, active, name)
            found = progress.achieved(seen, pending, me, plan)
            levels = {key for key in seen if key.startswith("level:")}
            equipment.save_seen(db, active, name, pending - seen | (set() if levels else {f"level:{me.level}"}), seen - pending - found - levels)
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        return progress.news(found, seen, me, plan)

    def wear_checks(self, item):
        """Por hueco, lo que impediría llevar todo el equipo con ese objeto. Sin build objetivo, solo mira el equipo actual."""
        try:
            found = self.load()
            return wear_checks(item, found.me, found.plan.outfit, found.settings["resist_goal"], found.quests)
        except BuildError:
            def read(db):
                active = equipment.active_character(db)
                return (equipment.load_character(db, active)[1], load_settings(db)["resist_goal"], equipment.load_quest_points(db, active)) if active else None

            if not (known := self._database(read)):
                return {}
            me, *aim = known
            return wear_checks(item, me, outfit_now(me), *aim)

    def weapon_placements(self, item):
        """[damage.Placement] con el objeto en cada hueco de armas. Sin build objetivo, con todas las habilidades del personaje."""
        try:
            found = self.load()
            return weapon_placements(found.me, item, found.plan.skills, found.plan.targets)
        except BuildError:
            def read(db):
                active = equipment.active_character(db)
                return equipment.load_character(db, active)[1] if active else None

            me = self._database(read)
            return weapon_placements(me, item) if me else []

    def gear_steps(self):
        """{título: paso} de las piezas por cambiar hacia el objetivo, o None si no hay plan. Con los de antes de equipar, «advances» dice qué ha cambiado."""
        try:
            return {step.title: step for phase in self.load().plan.phases for step in phase.steps if step.slot and not step.options}
        except BuildError:
            return None

    def advances(self, before, slot):
        """Líneas con los pasos de ese hueco que se han completado o han avanzado."""
        after = self.gear_steps()
        if before is None or after is None:
            return []
        found = []
        for title, step in before.items():
            if step.slot != slot:
                continue
            if title not in after:
                found.append(f"Plan step completed: {title}.")
            elif after[title].met > step.met:
                found.append(f"Plan step closer: {title}. Modifiers done: {after[title].met}, {step.met} before.")
        return found

    def check(self, build, keys, done, character=None):
        """Marca como hechos esos pasos o partes (progress.keys), con lo que lleva ahora el personaje, o les quita la marca. Lo hecho deja de estar pospuesto."""
        def write(db, active):
            stamps = equipment.load_stamps(db, active) if done else {}
            equipment.save_checks(db, active, build, keys, {key: progress.stamp(key, stamps) for key in keys} if done else None)
            if done:
                equipment.save_postponed(db, active, build, keys, False)

        self._change(write, character)

    def postpone(self, build, keys, postponed, character=None):
        """Deja para más adelante esos pasos o partes (progress.keys), o los recupera."""
        self._change(lambda db, active: equipment.save_postponed(db, active, build, keys, postponed), character)

    def save_file(self, build, character=None, replace=False):
        """Guarda el plan como .build. Devuelve (archivo, si ya existía). Si va por fases, ocupa siempre el mismo mientras siga como lo dejó la app
        y sustituye el que guardó una versión anterior; si no, crea otro o, con «replace», sustituye el que tenga ese nombre. Lo sustituido va a la papelera."""
        active, found, library, known = self._plan_file(build, character)
        follows = found.settings["plan_follow"]
        if known and follows and (path := library.folder / known[0]).exists() and (digest := library.rewrite(path, found.file_data(), known[1])):
            existed = True
        else:
            data = found.file_data()
            replace = replace or bool(follows and not known and self._old_file(library, data["name"]))
            existed = bool(replace and library.named(data["name"]))
            path = library.replace_data(data) if replace else library.add_data(data)
            digest = library.digest(path)
        self._database(lambda db: equipment.save_plan_file(db, active, build, path.name if follows else "", digest))
        return path, existed

    def follow(self, build="", character=None):
        """Pone al día el .build del plan y el filtro de objetos. Devuelve el motivo si no se puede, o ""."""
        return self._follow_plan(build, character) or self.follow_filter()

    def _filter(self):
        """(FilterFile, su contenido para la build objetivo del personaje activo)"""
        found = self.load()
        folder = self._database(load_folder) or default_folder()
        level = found.settings["filter_level"]
        file = lootfilter.FilterFile(folder)
        return file, lootfilter.make(found.data["name"], lootfilter.wishes(found.plan, found.checks), level, lootfilter.source(level, file.folder))

    def filter_state(self):
        """("", "own" o "changed": ver FilterFile.state, versión de NeverSink en la que se basaría)"""
        folder, level = self._database(lambda db: (load_folder(db) or default_folder(), load_settings(db)["filter_level"]))
        if not folder:
            return "", ""
        file = lootfilter.FilterFile(folder)
        try:
            return file.state(), lootfilter.source(level, file.folder).version
        except BuildError:
            return file.state(), ""

    def save_filter(self):
        """Crea o pone al día el filtro. Uno cambiado fuera de la app va antes a la papelera. Lanza BuildError si no se puede."""
        file, text = self._filter()
        file.write(text, True)

    def remove_filter(self):
        lootfilter.FilterFile(self._database(load_folder) or default_folder()).remove()

    def follow_filter(self, renewed=False):
        """Pone al día el filtro si el usuario lo ha creado y nadie más lo ha cambiado. Devuelve el motivo si no se puede, o "".

        «renewed»: ha llegado otra versión del de NeverSink, y se usa aunque el filtro no siga al plan.
        """
        folder, follows = self._database(lambda db: (load_folder(db) or default_folder(), load_settings(db)["filter_follow"]))
        if not folder or not (follows or renewed) or lootfilter.FilterFile(folder).state() != "own":
            return ""
        try:
            if not self.goal():
                return ""
            file, text = self._filter()
            file.write(text)
        except BuildError as error:
            return f"The item filter was not updated: {error}"
        return ""

    def _follow_plan(self, build="", character=None):
        """Pone al día el .build del plan, si se guardó, con la fase por la que va. Devuelve el motivo si no se puede, o "".

        Solo se llama tras una pulsación del usuario (docs/COMPLIANCE.md, «Archivos .build»).
        """
        try:
            build = build or self.goal()
            if not build or not self._database(lambda db: load_settings(db)["plan_follow"] and self._known_file(db, build, character)):
                return ""
            active, found, library, (name, digest) = self._plan_file(build, character)
            path, new = library.folder / name, ""
            if digest and path.exists():
                new = library.rewrite(path, found.file_data(), digest)
            there = path.exists()
            if new != digest or not there:
                self._database(lambda db: equipment.save_plan_file(db, active, build, name if there else "", new))
            if digest and not new and there:
                return f"{name} was changed outside the plan, so it no longer follows it. Save it again from the plan to get a new one."
        except BuildError as error:
            return f"The plan's .build was not updated: {error}"
        return ""

    def group(self, builds):
        """Las builds, cada una con sus planes guardados: ver «grouped»."""
        links, follow = self._database(lambda db: (equipment.load_plan_files(db), load_settings(db)["plan_follow"]))
        return grouped(builds, {file: (owner, follows and bool(follow)) for file, (owner, follows) in links.items()}, self.goal())

    def unlinked(self, build, character=None):
        """El .build de ese plan que guardó una versión anterior y que no se pone al día, o ""."""
        try:
            _, found, library, known = self._plan_file(build, character)
            old = found.settings["plan_follow"] and not known and self._old_file(library, f"{found.data['name']}{PLAN_SUFFIX}")
            return old.path.name if old else ""
        except BuildError:
            return ""

    def _old_file(self, library, name):
        """El plan con ese nombre que creó la app y que no es de ningún personaje, o None."""
        old = library.named(name)
        ours = old and field_text(old.data, "description").startswith(PLAN_MARK)
        return old if ours and not self._database(lambda db: equipment.is_plan_file(db, old.path.name)) else None

    @staticmethod
    def _known_file(db, build, character):
        active = character or equipment.active_character(db)
        return equipment.load_plan_file(db, active, build) if active else None

    def _plan_file(self, build, character):
        """(personaje, Found, Library, lo que se sabe de su archivo)"""
        active = character or self._database(equipment.active_character)
        found = self.load(build, active)
        folder, known = self._database(lambda db: (load_folder(db) or default_folder(), self._known_file(db, build, active)))
        return active, found, Library(folder), known

    def _change(self, work, character):
        """Hace todos los cambios de work(db, personaje) o ninguno."""
        def write(db):
            active = character or equipment.active_character(db)
            db.execute("BEGIN IMMEDIATE")
            try:
                work(db, active)
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

        self._database(write)

    def dismiss(self, build, character=None):
        """Da por visto lo conseguido: lo siguiente se cuenta desde aquí."""
        def write(db):
            active = character or equipment.active_character(db)
            level = db.execute("SELECT level FROM character WHERE id = ?", (active,)).fetchone()[0]
            made = self._made.get((active, build))
            pending = {key for phase in made[1].phases for step in phase.steps for key in progress.keys(step)} if made else set()
            equipment.save_seen(db, active, build, pending | {f"level:{level}"}, equipment.load_seen(db, active, build))
            if made:
                self._made[active, build] = *made[:2], []

        self._database(write)

    def keep(self, item, raw, kept=True, character=None):
        """Guarda un objeto para los planes del personaje activo, o lo quita."""
        def write(db):
            if active := character or equipment.active_character(db):
                known = find_kept(equipment.load_kept(db, active), item, raw)
                if kept != bool(known):
                    equipment.keep_item(db, active, known or raw, kept)

        self._database(write)
