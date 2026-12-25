"""Precios: listas de poe.ninja para únicos y divisas, y estimaciones de StashSage para raros."""
import json
import re
import time
from dataclasses import dataclass, field

from gi.repository import GLib

from pathcompanion.equipment import OFF_HAND, ONE_HAND, TWO_HAND, possible_slots
from pathcompanion.net import NINJA, STASHSAGE
from pathcompanion.settings import load_settings, load_text

CACHE_SECONDS = 3600  # poe.ninja actualiza cada hora y pide no consultar más a menudo
PAUSE_SECONDS = 300   # tras un error, antes de volver a intentarlo
NO_KEY = "Para valorar objetos raros, añade tu clave de StashSage en «Ajustes»."
_UNIQUE_TYPES = {
    "Rings": "UniqueAccessories", "Amulets": "UniqueAccessories", "Belts": "UniqueAccessories",
    "Jewels": "UniqueJewels", "Charms": "UniqueCharms", "Life Flasks": "UniqueFlasks", "Mana Flasks": "UniqueFlasks",
    "Relics": "UniqueSanctumRelics", "Tablet": "UniqueTablets", "Tablets": "UniqueTablets",
}
_EXCHANGE_HINTS = [
    (r"Verisium|Alloy|\bOre$", "Verisium"), (r"Essence", "Essences"), (r"Soul Core", "SoulCores"), (r"\bRune\b", "Runes"),
    (r"Idol|^Carved ", "Idols"), (r"^Uncut ", "UncutGems"), (r"^Omen ", "Ritual"), (r"\bFlux\b", "Expedition"),
    (r"Liquid ", "Delirium"), (r"Catalyst|^Breach", "Breach"), (r"(Collarbone|Jawbone|Rib|Gaze)$", "Abyss"), (r"Fragment|Key$", "Fragments"),
]
_EXCHANGE = ["Currency", "Fragments", "Ritual", "Runes", "Abyss", "Breach", "Delirium", "Essences", "SoulCores",
             "Idols", "Expedition", "Verisium", "UncutGems", "LineageSupportGems"]
_UNITS = {"divine": "div", "exalted": "ex", "chaos": "chaos"}


@dataclass
class Quote:
    price: str
    details: list[str] = field(default_factory=list)
    similar: list[tuple[str, str]] = field(default_factory=list)


def unique_type(item_class):
    if item_class in ONE_HAND | TWO_HAND:
        return "UniqueWeapons"
    if item_class in OFF_HAND or possible_slots(item_class) and item_class not in _UNIQUE_TYPES:
        return "UniqueArmours"
    return _UNIQUE_TYPES.get(item_class)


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
    return {"primary": data["core"]["primary"], "rates": rates, "entries": entries}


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


def exalts(value, per_divine):
    return money(value / per_divine, "divine", {"exalted": per_divine}) if per_divine else f"{_number(value)} ex"


def _number(value):
    text = f"{value:.0f}" if value >= 100 else f"{value:.1f}" if value >= 1 else f"{value:.2g}"
    return text.removesuffix(".0").replace(".", ",")


def _age(seconds):
    minutes = int(max(0, seconds) // 60)
    return "ahora mismo" if minutes < 1 else f"hace {minutes} min" if minutes < 60 else f"hace {minutes // 60} h"


def read_prediction(data):
    """Quote a partir de la respuesta de StashSage. Mismos errores que summarize."""
    model, knn = data["xgb"], data.get("knn") or {}
    divine = float((data.get("currency_conversions") or {}).get("divine_to_exalt") or 0)
    summary = knn.get("summary") or {}
    low, high = model.get("bucket_low"), model.get("bucket_high")
    details = []
    if low is not None:
        details.append(f"Entre {exalts(low, divine)} y {exalts(high, divine)}" if high is not None else f"Más de {exalts(low, divine)}")
    if summary.get("median") is not None:
        details.append(f"Mediana de {summary['count']} objetos parecidos: {exalts(summary['median'], divine)}")
    trained = str((data.get("release") or {}).get("training_data_as_of") or "")[:10]
    details.append("Estimación de StashSage" + (f" con datos del {trained}" if trained else ""))
    similar = [(str(n.get("item_name") or n.get("base_type") or "?"), exalts(n["price_exalts"], divine))
               for n in knn.get("neighbors") or [] if n.get("price_exalts") is not None]
    return Quote(f"≈ {exalts(float(model['predictions']['xgb']), divine)}", details, similar[:5])


class Market:
    def __init__(self, open_db, client, load_key, now=time.time):
        self._open_db, self._client, self._load_key, self._now = open_db, client, load_key, now
        self._waiting = {}  # descarga en curso: funciones que la esperan
        self._paused = {}   # servicio: momento a partir del cual se puede reintentar
        self._predictions = {}

    def _with_db(self, work):
        db = self._open_db()
        try:
            return work(db)
        finally:
            db.close()

    def price(self, item, raw, done):
        """Llama a done(Quote o mensaje). Devuelve False, sin llamar, si este objeto no se consulta."""
        if not self._with_db(load_settings)["online"]:
            return False
        if item.rarity == "Unique":
            kind = unique_type(item.item_class)
            if not kind:
                return False
            self._league(lambda league: self._search([("stash/current/item", kind)], league, item, done), done)
        elif item.rarity == "Rare" and "Unidentified" not in item.flags:
            self._load_key(lambda key: self._predict(raw, key, done))
        elif item.rarity in ("Normal", "Magic", "Rare") and (possible_slots(item.item_class) or item.item_class in _UNIQUE_TYPES):
            return False
        else:
            kinds = [("exchange/current", kind) for kind in exchange_types(item)]
            self._league(lambda league: self._search(kinds, league, item, done), done)
        return True

    # poe.ninja

    def leagues(self, done):
        """Llama a done(ligas, segundos desde la descarga); ligas es None si no hay datos."""
        self._cached("leagues", "leagues", lambda data: [str(league["id"]) for league in data], done)

    def _league(self, found, failed):
        if chosen := self._with_db(lambda db: load_text(db, "league")):
            found(chosen)
            return
        # La primera de la lista es la liga actual.
        self.leagues(lambda names, _age: found(names[0]) if names else failed("No se ha podido consultar poe.ninja."))

    def _search(self, kinds, league, item, done):
        (route, kind), *rest = kinds
        query = f"{route}/overview?league={GLib.uri_escape_string(league, None, False)}&type={kind}"

        def loaded(overview, age):
            if overview is None:
                done("No se ha podido consultar poe.ninja.")
            elif entry := find_entry(overview, item):
                done(self._quote(entry, overview, item, league, age))
            elif not rest:
                done(f"Sin precio en poe.ninja para {league}.")
            elif age:
                self._search(rest, league, item, done)
            else:  # recién descargada: se espacian las peticiones
                GLib.timeout_add(1000, lambda: self._search(rest, league, item, done) and False)

        self._cached(f"{league}/{kind}", query, summarize, loaded)

    @staticmethod
    def _quote(entry, overview, item, league, age):
        value, listings = entry[3:]
        units = overview["primary"], overview["rates"]
        details = []
        stack = re.match(r"[\d,]+", next((v for k, v in item.properties if k == "Stack Size"), ""))
        if stack and (count := int(stack[0].replace(",", ""))) > 1:
            details.append(f"Los {count}: {money(value * count, *units)}")
        if listings:
            details.append(f"{listings} en venta. No tiene en cuenta tus tiradas.")
        details.append(f"poe.ninja, {league}, {_age(age)}")
        return Quote(money(value, *units), details)

    def _cached(self, key, query, convert, done):
        row = self._with_db(lambda db: db.execute("SELECT fetched_at, data FROM price_cache WHERE key = ?", (key,)).fetchone())
        now = self._now()
        old = (json.loads(row[1]), max(1, now - row[0])) if row else (None, 0)
        if row and 0 <= now - row[0] < CACHE_SECONDS or now < self._paused.get("ninja", 0):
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
                self._paused["ninja"] = self._now() + max(wait, PAUSE_SECONDS)
            else:
                self._with_db(lambda db: db.execute("INSERT OR REPLACE INTO price_cache VALUES (?, ?, ?)",
                                                    (key, int(self._now()), json.dumps(fresh))))
                result = fresh, 0
            for waiter in self._waiting.pop(key):
                waiter(*result)

        self._client.request(NINJA + query, received, self._contact())

    def _contact(self):
        return self._with_db(lambda db: load_text(db, "contact"))

    # StashSage

    def _predict(self, raw, key, done):
        if not key:
            done(NO_KEY)
            return
        text = "\n".join(line for line in raw.splitlines() if not line.startswith("Note: "))
        league = self._with_db(lambda db: load_text(db, "league"))
        if known := self._predictions.get((text, league)):
            done(known)
            return
        if self._now() < self._paused.get("stashsage", 0):
            done("StashSage pide esperar un poco antes de volver a consultar.")
            return

        def received(status, data, wait):
            if status == 200:
                try:
                    quote = read_prediction(data)
                except (KeyError, TypeError, ValueError, AttributeError):
                    done("StashSage ha respondido algo que no se entiende.")
                    return
                if len(self._predictions) >= 100:
                    self._predictions.clear()
                self._predictions[text, league] = quote
                done(quote)
                return
            if status in (401, 403, 429, 500, 503):
                self._paused["stashsage"] = self._now() + max(wait, 60 if status == 429 else 10)
            done({0: "No hay conexión con StashSage.", 400: "StashSage no admite este objeto o esta liga.",
                  401: "StashSage no acepta la clave. Revísala en «Ajustes».", 404: "StashSage no valora este tipo de objeto.",
                  429: "StashSage pide esperar un poco antes de volver a consultar."}.get(status, "StashSage no está disponible ahora."))

        body = {"item_text": text, "source": "PathCompanion"} | ({"league": league} if league else {})
        self._client.request(STASHSAGE + "predict", received, self._contact(), {"X-API-Key": key}, body)

    def key_changed(self):
        self._paused.pop("stashsage", None)
