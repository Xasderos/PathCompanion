"""Precios de divisas y similares con las listas de poe.ninja. Los demás objetos usan trade.py."""
import json
import re
import time
from dataclasses import dataclass, field

from gi.repository import GLib

from pathcompanion.equipment import possible_slots
from pathcompanion.net import NINJA, picture_path
from pathcompanion.passives import all_gems
from pathcompanion.settings import load_settings, load_text

CACHE_SECONDS = 3600  # poe.ninja actualiza cada hora y pide no consultar más a menudo
PICTURE_LIST_SECONDS = 7 * 86400  # para saber qué imagen tiene cada cosa no hace falta una lista reciente
PAUSE_SECONDS = 300   # tras un error, antes de volver a intentarlo
_OTHER_GEAR = {"Jewels", "Charms", "Life Flasks", "Mana Flasks", "Relics", "Tablet", "Tablets"}
_EXCHANGE_HINTS = [
    (r"Verisium|Alloy|\bOre$", "Verisium"), (r"Essence", "Essences"), (r"Soul Core", "SoulCores"), (r"\bRune\b", "Runes"),
    (r"Idol|^Carved ", "Idols"), (r"^Uncut ", "UncutGems"), (r"^Omen ", "Ritual"), (r"\bFlux\b", "Expedition"),
    (r"Liquid ", "Delirium"), (r"Catalyst|^Breach", "Breach"), (r"(Collarbone|Jawbone|Rib|Gaze)$", "Abyss"), (r"Fragment|Key$", "Fragments"),
]
_EXCHANGE = ["Currency", "Fragments", "Ritual", "Runes", "Abyss", "Breach", "Delirium", "Essences", "SoulCores",
             "Idols", "Expedition", "Verisium", "UncutGems", "LineageSupportGems"]
_MATERIALS = ["Currency", "Essences", "Ritual", "Abyss"]  # orbes, esencias, presagios y huesos
_UNITS = {"divine": "div", "exalted": "ex", "chaos": "chaos"}


@dataclass
class Quote:
    price: str
    details: list[str] = field(default_factory=list)
    picture: str = ""  # ruta de su imagen, para pictures.py


@dataclass
class Prices:
    """Lo que cuestan los materiales de fabricación."""
    values: dict[str, float]  # nombre -> precio en «primary»
    primary: str
    rates: dict[str, float]
    source: str  # de dónde y de cuándo son

    @property
    def base(self):
        """Lo que se cuenta por cada base blanca, que no sale en poe.ninja: un Exalted Orb."""
        return 1 / self.rates["exalted"]

    def of(self, *names):
        """Suma de los precios, o None si falta alguno."""
        found = [self.values.get(name) for name in names]
        return None if None in found else sum(found)

    def text(self, value):
        return money(value, self.primary, self.rates)


def plain_name(name):
    """Sin acentos: poe.ninja los pone en nombres que en los datos de las gemas no los llevan."""
    return GLib.str_to_ascii(name, None)


def exchange_kind(name):
    """La lista de poe.ninja en la que debería estar."""
    if any(gem.kind == "l" and gem.name == name for gem in all_gems()):
        return "LineageSupportGems"
    return next((kind for pattern, kind in _EXCHANGE_HINTS if re.search(pattern, name)), "Currency")


def exchange_types(item):
    if item.item_class in ("Support Gems", "Skill Gems"):
        return ["LineageSupportGems"]
    first = [kind for pattern, kind in _EXCHANGE_HINTS if re.search(pattern, item.name)][:1]
    return first + [kind for kind in _EXCHANGE if kind not in first]


def summarize(data):
    """Reduce una respuesta de poe.ninja a lo que se usa. Lanza KeyError, TypeError o ValueError si no tiene la forma esperada."""
    names = {i["id"]: i["name"] for i in data.get("items", [])}
    entries = []
    for line in data["lines"]:
        name = line.get("name") or names.get(line["id"])
        if name and line.get("primaryValue"):
            entries.append([name, line.get("baseType", ""), bool(line.get("corrupted")), float(line["primaryValue"]), line.get("listingCount")])
    rates = {k: float(v) for k, v in data["core"]["rates"].items()}
    pictures = {plain_name(i["name"]): path for i in data.get("items", []) if (path := picture_path(i.get("image")))}
    return {"primary": data["core"]["primary"], "rates": rates, "entries": entries, "pictures": pictures}


def find_entry(overview, item):
    names = {item.name}
    levels = [v for k, v in item.properties if k == "Level"] + [item.level]
    names |= {f"{item.name} (Level {re.match(r'\d+', str(level))[0]})" for level in levels if re.match(r"\d+", str(level))}
    found = [e for e in overview["entries"] if e[0] in names and (not e[1] or e[1] == item.base)]
    corrupted = "Corrupted" in item.flags
    return min(found, key=lambda e: e[2] != corrupted, default=None)


def money(value, primary, rates):
    if value < 1 and "exalted" in rates:
        value, primary = value * rates["exalted"], "exalted"
    return f"{_number(value)} {_UNITS.get(primary, primary)}"


def _number(value):
    text = f"{value:.0f}" if value >= 100 else f"{value:.1f}" if value >= 1 else f"{value:.2g}"
    return text.removesuffix(".0")


def _age(seconds):
    minutes = int(max(0, seconds) // 60)
    return "just now" if minutes < 1 else f"{minutes} min ago" if minutes < 60 else f"{minutes // 60} h ago"


class Market:
    def __init__(self, open_db, client, now=time.time):
        self._open_db, self._client, self._now = open_db, client, now
        self._waiting = {}  # descarga en curso: funciones que la esperan
        self._paused = 0    # momento a partir del cual se puede reintentar

    def _with_db(self, work):
        db = self._open_db()
        try:
            return work(db)
        finally:
            db.close()

    def price(self, item, done):
        """Llama a done(Quote o mensaje). Devuelve False, sin llamar, si este objeto no se consulta."""
        if not self._with_db(load_settings)["online"]:
            return False
        if item.rarity in ("Magic", "Rare", "Unique") or possible_slots(item.item_class) or item.item_class in _OTHER_GEAR:
            return False
        kinds = [("exchange/current", kind) for kind in exchange_types(item)]
        self._league(lambda league: self._search(kinds, league, item, done), done)
        return True

    def materials(self, done):
        """Llama a done(Prices o mensaje). Devuelve False, sin llamar, si está desactivado."""
        settings = self._with_db(load_settings)
        if not settings["online"] or not settings["craft_by_price"]:
            return False
        self._league(lambda league: self._gather(_MATERIALS, league, {}, 0, done), done)
        return True

    def _gather(self, kinds, league, values, oldest, done):
        kind, *rest = kinds

        def loaded(overview, age):
            if overview is None or "exalted" not in overview["rates"]:
                done("Could not get prices from poe.ninja.")
                return
            values.update((name, value) for name, _, _, value, _ in overview["entries"])
            if not rest:
                done(Prices(values, overview["primary"], overview["rates"], f"poe.ninja, {league}, {_age(max(oldest, age))}"))
            elif age:
                self._gather(rest, league, values, max(oldest, age), done)
            else:  # recién descargada: se espacian las peticiones
                GLib.timeout_add(1000, lambda: self._gather(rest, league, values, oldest, done) and False)

        self._overview("exchange/current", kind, league, loaded)

    def pictures(self, kind, online, done):
        """Llama a done({nombre sin acentos: ruta de su imagen} o None, si se acaba de descargar). Sirve la lista de cualquier liga."""
        row = self._with_db(lambda db: db.execute(
            "SELECT fetched_at, data FROM price_cache WHERE key LIKE ? ORDER BY fetched_at DESC LIMIT 1", (f"%/{kind}",)).fetchone())
        saved = json.loads(row[1]).get("pictures") if row else None
        if not online or saved and self._now() - row[0] < PICTURE_LIST_SECONDS:
            done(saved, False)
            return
        self._league(lambda league: self._overview("exchange/current", kind, league, lambda overview, age: done(
            overview.get("pictures") if overview else None, not age)), lambda _: done(None, False))

    def leagues(self, done):
        """Llama a done(ligas, segundos desde la descarga); ligas es None si no hay datos."""
        self._cached("leagues", "leagues", lambda data: [str(league["id"]) for league in data], done)

    def _league(self, found, failed):
        if chosen := self._with_db(lambda db: load_text(db, "league")):
            found(chosen)
            return
        # La primera de la lista es la liga actual.
        self.leagues(lambda names, _age: found(names[0]) if names else failed("Could not reach poe.ninja."))

    def trade_league(self, found, failed):
        """Llama a found(liga) para el enlace de trade. Sin conexión, usa la última lista descargada."""
        def missing(_=None):
            failed("Choose your league in “Settings” to search on trade.")

        if self._with_db(load_settings)["online"]:
            self._league(found, missing)
            return
        chosen = self._with_db(lambda db: load_text(db, "league"))
        row = self._with_db(lambda db: db.execute("SELECT data FROM price_cache WHERE key = 'leagues'").fetchone())
        names = [chosen] if chosen else json.loads(row[0]) if row else []
        found(names[0]) if names else missing()

    def _search(self, kinds, league, item, done):
        (route, kind), *rest = kinds

        def loaded(overview, age):
            if overview is None:
                done("Could not reach poe.ninja.")
            elif entry := find_entry(overview, item):
                done(self._quote(entry, overview, item, league, age))
            elif not rest:
                done(f"No price on poe.ninja for {league}.")
            elif age:
                self._search(rest, league, item, done)
            else:  # recién descargada: se espacian las peticiones
                GLib.timeout_add(1000, lambda: self._search(rest, league, item, done) and False)

        self._overview(route, kind, league, loaded)

    def _overview(self, route, kind, league, done):
        query = f"{route}/overview?league={GLib.uri_escape_string(league, None, False)}&type={kind}"
        self._cached(f"{league}/{kind}", query, summarize, done)

    @staticmethod
    def _quote(entry, overview, item, league, age):
        value, listings = entry[3:]
        units = overview["primary"], overview["rates"]
        details = []
        stack = re.match(r"[\d,]+", next((v for k, v in item.properties if k == "Stack Size"), ""))
        if stack and (count := int(stack[0].replace(",", ""))) > 1:
            details.append(f"All {count}: {money(value * count, *units)}")
        if listings:
            details.append(f"{listings} listed")
        details.append(f"poe.ninja, {league}, {_age(age)}")
        return Quote(money(value, *units), details, overview.get("pictures", {}).get(plain_name(entry[0]), ""))

    def _cached(self, key, query, convert, done):
        row = self._with_db(lambda db: db.execute("SELECT fetched_at, data FROM price_cache WHERE key = ?", (key,)).fetchone())
        now = self._now()
        old = (json.loads(row[1]), max(1, now - row[0])) if row else (None, 0)
        if row and 0 <= now - row[0] < CACHE_SECONDS or now < self._paused:
            done(*old)
            return
        waiting = self._waiting.setdefault(key, [])
        waiting.append(done)
        if len(waiting) > 1:
            return

        def received(status, data, wait):
            result = old
            try:
                if status != 200:
                    raise ValueError(status)
                fresh = convert(data)
            except (KeyError, TypeError, ValueError, AttributeError):
                self._paused = self._now() + max(wait, PAUSE_SECONDS)
            else:
                self._with_db(lambda db: db.execute("INSERT OR REPLACE INTO price_cache VALUES (?, ?, ?)",
                                                    (key, int(self._now()), json.dumps(fresh))))
                result = fresh, 0
            for waiter in self._waiting.pop(key):
                waiter(*result)

        self._client.request(NINJA + query, received, self._contact())

    def _contact(self):
        return self._with_db(lambda db: load_text(db, "contact"))
