import csv
import re
from dataclasses import asdict, dataclass
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from portal.language import NAMES, message
from portal.llm import AI, object_schema
from portal.settings import ROOT

CATALOGUE = ROOT / "data" / "catalogue.csv"
USE_CASES_MS = ROOT / "data" / "use_cases_ms.csv"
FITS = ("strong", "partial", "weak")
LANGUAGE_WORDS = re.compile(r"\b(BM|bahasa|melayu|malay|english|inggeris|chinese|mandarin|cina|tamil|languages?)\b", re.I)
STAIRS = re.compile(r"\b(stairs?|tangga)\b", re.I)
LIFT = re.compile(r"\b(lifts?|lif)\b", re.I)
DENIED = re.compile(r"\b(not|no|cannot|without|tidak|tanpa|bukan|tiada)\b|n't", re.I)
CLAUSES = re.compile(r"[.,;]|\b(?:but|although|tetapi|namun|walaupun)\b", re.I)


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    category: str
    use_case: str
    setting: str
    payload_kg: float
    runtime_h: float
    lift: bool
    languages: str
    price_rm: str
    lead_weeks: int
    use_case_ms: str

    @property
    def moves(self) -> bool:
        return "robot" in self.category.lower()

    @property
    def lowest_price(self) -> float:
        return prices(self.price_rm)[0]

    @property
    def highest_price(self) -> float:
        return prices(self.price_rm)[-1]


def prices(text: str) -> list[float]:
    found = re.findall(r"(\d+(?:[.,]\d+)*)\s*(k)?", text.lower())
    return [float(number.replace(",", "")) * (1000 if thousand else 1) for number, thousand in found]


def load_catalogue(path=CATALOGUE) -> list[Product]:
    wanted = {
        "id": "id",
        "name": "name",
        "category": "category",
        "usecase": "use_case",
        "setting": "setting",
        "payload": "payload_kg",
        "runtime": "runtime_h",
        "lift": "lift",
        "languages": "languages",
        "price": "price_rm",
        "leadtime": "lead_weeks",
    }
    with open(USE_CASES_MS, encoding="utf-8", newline="") as file:
        malay = {row["ID"]: row["Kegunaan"] for row in csv.DictReader(file)}
    products = []
    with open(path, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            values = {}
            for header, value in row.items():
                short = re.sub(r"[^a-z]", "", (header or "").lower())
                field = next((field for start, field in wanted.items() if short.startswith(start)), None)
                if field:
                    values[field] = (value or "").strip()
            values["payload_kg"] = float(values["payload_kg"])
            values["runtime_h"] = float(values["runtime_h"])
            values["lift"] = values["lift"].lower() in ("yes", "true", "y", "1")
            values["lead_weeks"] = int(values["lead_weeks"])
            values["price_rm"] = values["price_rm"].replace("–", "-")
            values["use_case_ms"] = malay.get(values["id"], values["use_case"])
            products.append(Product(**values))
    return products


def made_for(product: Product, language: str) -> str:
    return f"Made for: {product.use_case}." if language == "en" else f"Dibuat untuk: {product.use_case_ms}."


NUMBER = {"type": ["number", "null"]}
NEED_SCHEMA = object_schema(
    situation={"type": "string"},
    task={"type": "string"},
    clear={"type": "boolean"},
    question={"type": "string"},
    setting={"type": "string", "enum": ["indoor", "outdoor", "unknown"]},
    route={"type": "string"},
    needs_lift={"type": "boolean"},
    carries={"type": "boolean"},
    load_kg=NUMBER,
    budget_rm=NUMBER,
    deadline_weeks=NUMBER,
    languages={"type": "array", "items": {"type": "string", "enum": ["BM", "EN", "ZH", "TA"]}},
)
RANK_SCHEMA = object_schema(
    picks={
        "type": "array",
        "items": object_schema(id={"type": "string"}, fit={"type": "string", "enum": list(FITS)}, reason={"type": "string"}),
    },
)

PROBLEMS = {
    "lift": {"en": "can't use lifts", "ms": "tidak boleh menggunakan lif"},
    "setting": {"en": "made for {0} use", "ms": "dibuat untuk kegunaan {0}"},
    "load": {"en": "carries up to {0:g} kg", "ms": "membawa sehingga {0:g} kg sahaja"},
    "no_load": {"en": "not made to carry loads", "ms": "tidak dibuat untuk membawa muatan"},
    "budget": {"en": "starts above the budget (RM {0})", "ms": "harga bermula melebihi bajet (RM {0})"},
    "deadline": {"en": "takes {0} weeks to arrive", "ms": "mengambil masa {0} minggu untuk tiba"},
    "language": {"en": "doesn't support {0}", "ms": "tidak menyokong {0}"},
}
OVER_BUDGET = {
    "en": "The price range (RM {0}) goes above the budget, so ask for a quote first.",
    "ms": "Julat harga (RM {0}) boleh melebihi bajet, jadi minta sebut harga dahulu.",
}
SETTINGS_MS = {"indoor": "dalam bangunan", "outdoor": "luar bangunan"}


def problems(product: Product, need: dict, language: str) -> list[str]:
    found = []

    def add(key, *values):
        found.append(PROBLEMS[key][language].format(*values))

    if need["needs_lift"] and product.moves and not product.lift:
        add("lift")
    setting = product.setting.lower()
    if need["setting"] in ("indoor", "outdoor") and need["setting"] not in setting and ("indoor" in setting or "outdoor" in setting):
        add("setting", SETTINGS_MS.get(setting, setting) if language == "ms" else setting)
    if (need["carries"] or need["load_kg"]) and product.payload_kg == 0:
        add("no_load")
    elif need["load_kg"] and product.payload_kg < need["load_kg"]:
        add("load", product.payload_kg)
    if need["budget_rm"] and product.lowest_price > need["budget_rm"]:
        add("budget", product.price_rm)
    if need["deadline_weeks"] and product.lead_weeks > need["deadline_weeks"]:
        add("deadline", product.lead_weeks)
    missing = [code for code in need["languages"] if code not in product.languages.upper().split("/")]
    if missing:
        add("language", ", ".join(missing))
    return found


def budget_note(product: Product, need: dict, language: str) -> str:
    budget = need["budget_rm"]
    if budget and product.lowest_price <= budget < product.highest_price:
        return OVER_BUDGET[language].format(product.price_rm)
    return ""


def describe(product: Product, found: list[str], language: str) -> str:
    use_case = product.use_case if language == "en" else f"{product.use_case} ({product.use_case_ms})"
    return (
        f"{product.id} | {product.name} | {product.category} | {use_case} | setting {product.setting} | payload {product.payload_kg:g} kg | "
        f"runtime {product.runtime_h:g} h | can ride lifts: {'yes' if product.lift else 'no'} | languages {product.languages} | RM {product.price_rm} | "
        f"lead time {product.lead_weeks} weeks" + (f" | can't meet this need: {', '.join(found)}" if found else "")
    )


def digits(text: str) -> set[str]:
    return {number.replace(",", "") for number in re.findall(r"\d+(?:[.,]\d+)*", text)}


def false_claim(reason: str, product: Product) -> bool:
    about_lifts = [clause for clause in CLAUSES.split(reason) if LIFT.search(clause)]
    wrong = any(bool(DENIED.search(clause)) == product.lift for clause in about_lifts)
    return wrong or bool(STAIRS.search(reason))


def finish_picks(picks: list[dict], products: list[Product], found: dict[str, list[str]], need_text: str, language: str) -> list[dict]:
    by_id = {product.id: product for product in products}
    chosen = {}
    for pick in picks:
        product_id = pick["id"].strip().upper()
        if product_id in by_id and product_id not in chosen:
            chosen[product_id] = (pick["fit"] if pick["fit"] in FITS else "weak", pick["reason"].strip())
    spare = sorted((product for product in products if product.id not in chosen), key=lambda product: len(found[product.id]))
    for product in spare[: max(0, 3 - len(chosen))]:
        chosen[product.id] = ("weak", "")
    results = []
    for product_id, (fit, reason) in chosen.items():
        product = by_id[product_id]
        known = digits(describe(product, found[product_id], language) + " " + need_text)
        known |= {f"{price:g}" if price < 1000 else str(int(price)) for price in prices(product.price_rm)}
        if found[product_id] or not reason or false_claim(reason, product) or not digits(reason) <= known:
            reason = made_for(product, language)
        if found[product_id]:
            fit = "weak"
        results.append({**asdict(product), "fit": fit, "reason": reason, "problems": found[product_id]})
    results.sort(key=lambda result: (FITS.index(result["fit"]), bool(result["problems"])))
    return results[:3]


class State(TypedDict, total=False):
    text: str
    language: str
    may_ask: bool
    need: dict
    question: str
    picks: list[dict]


def build_graph(ai: AI, products: list[Product]):
    def read_need(state: State) -> State:
        content = f"<need>\n{state['text']}\n</need>\n\nWrite the question in {NAMES[state['language']]}."
        need = ai.ask("need", content, NEED_SCHEMA)
        return {"need": need if LANGUAGE_WORDS.search(state["text"]) else {**need, "languages": []}}

    def next_step(state: State) -> str:
        clear = state["need"]["clear"] or bool(state["need"]["task"].strip())
        return "clarify" if state["may_ask"] and not clear else "recommend"

    def clarify(state: State) -> State:
        return {"question": state["need"]["question"].strip() or message("clarify", state["language"])}

    def recommend(state: State) -> State:
        language = state["language"]
        found = {product.id: problems(product, state["need"], language) for product in products}
        listed = "\n".join(describe(product, found[product.id], language) for product in products)
        content = f"<need>\n{state['text']}\n</need>\n\nTask in short: {state['need']['task']}\n\nCatalogue:\n{listed}\n\nWrite the reasons in {NAMES[language]}."
        reply = ai.ask("recommend", content, RANK_SCHEMA)
        picks = finish_picks(reply["picks"], products, found, state["text"], language)
        notes = {product.id: budget_note(product, state["need"], language) for product in products}
        return {"picks": [{**pick, "note": notes[pick["id"]]} for pick in picks]}

    graph = StateGraph(State)
    graph.add_node("read_need", read_need)
    graph.add_node("clarify", clarify)
    graph.add_node("recommend", recommend)
    graph.add_edge(START, "read_need")
    graph.add_conditional_edges("read_need", next_step, ["clarify", "recommend"])
    graph.add_edge("clarify", END)
    graph.add_edge("recommend", END)
    return graph.compile()
