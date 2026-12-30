"""Las piezas que el usuario está fabricando, para que cada copia continúe la guía de la anterior. Común a la ventana y al panel.

Solo vive en memoria y mientras la guía de un objeto está abierta: no lee nada por su cuenta (docs/COMPLIANCE.md).
"""
import time

from gi.repository import GLib

from pathcompanion.builds import BuildError
from pathcompanion.craftguide import BUDGETS, EFFORT, Aim, Session, choose_aim, judge_base, plan_guide, spent_on
from pathcompanion.market import Prices
from pathcompanion.settings import load_settings, save_setting

_MOST = 8  # piezas a medias que se recuerdan
_TURN = 0.012  # segundos seguidos que se calcula antes de atender a la interfaz


class Crafting:
    def __init__(self, open_db, plans, market):
        self._open_db, self._plans, self._market = open_db, plans, market
        self._sessions = []  # la última usada, al final
        self._level = 0  # el del personaje, al pedir el plan
        self.active = False  # si lo que está a la vista es una guía

    def _settings(self, work=load_settings):
        db = self._open_db()
        try:
            return work(db)
        finally:
            db.close()

    def available(self, item, settings):
        return bool(settings["crafting"]) and item.rarity in ("Normal", "Magic", "Rare")

    def resume(self, item):
        """Si el objeto continúa una pieza a medias. Apunta en ella lo que se ha gastado desde la copia anterior."""
        for session in reversed(self._sessions):
            if session.follow(item):
                self._sessions.remove(session)
                self._sessions.append(session)
                return True
        return False

    def open(self, item):
        """La Session del objeto, nueva si no continúa ninguna."""
        if not self.resume(item):
            self._sessions = [*self._sessions, Session(item)][-_MOST:]
        return self._sessions[-1]

    def aims(self, item):
        """[Aim] que pide el plan para esa clase de objeto, o el motivo si no se puede saber."""
        try:
            found = self._plans.load()
        except BuildError as error:
            return str(error)
        self._level, plan, found = found.me.level, found.plan, {}
        for phase in plan.phases:
            for step in phase.steps:
                if step.craft and step.craft.request[0] == item.item_class:
                    item_class, base, lines, _ = step.craft.request
                    found.setdefault(step.key, Aim(step.key, step.title, item_class, base, tuple(lines), not step.optional))
        return list(found.values())

    def aim(self, session, item, aims):
        """La pieza elegida o, si no se ha elegido, la que mejor le va al objeto."""
        chosen = next((a for a in aims if a.key == session.aim), None) or choose_aim(aims, item)
        session.aim = chosen.key
        return chosen

    def budget(self):
        return BUDGETS[self._settings()["craft_budget"]]

    def move_budget(self, step):
        def change(db):
            save_setting(db, "craft_budget", load_settings(db)["craft_budget"] + step)

        self._settings(change)

    def guide(self, session, item, aim, done, wanted=lambda: True):
        """Llama a done(Guide, lo gastado, origen de los precios) cuando esté: con muchos modificadores tarda unos segundos, y se calcula a ratos para no
        detener la interfaz. Lo deja si «wanted» dice que ya no hace falta."""
        settings = self._settings()
        budget, options = BUDGETS[settings["craft_budget"]], [bool(settings[key]) for key in ("craft_relaxed", "craft_by_base", "craft_corrupt")]
        another = EFFORT[judge_base(item, aim, self._level, options[0])[0]][1] if options[1] else 1

        def start(prices):
            known = prices if isinstance(prices, Prices) else None
            spent = spent_on(session.used, known, another)

            work = plan_guide(item, aim, budget, spent, known, self._level, *options)

            def advance():
                if not wanted():
                    return GLib.SOURCE_REMOVE
                limit = time.monotonic() + _TURN
                try:
                    while time.monotonic() < limit:
                        next(work)
                except StopIteration as end:
                    if session.item is item:
                        session.advised, session.done = end.value.materials, end.value.done
                    done(end.value, spent, known.source if known else prices or "")
                    return GLib.SOURCE_REMOVE
                return GLib.SOURCE_CONTINUE

            GLib.idle_add(advance)

        if not self._market.materials(start):
            start("")
