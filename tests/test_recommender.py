import pytest

from portal.recommender import budget_note, false_claim, load_catalogue, made_for, prices, problems

HOSPITAL = "We need to deliver medicine across 3 floors of a hospital."


def need(**changes):
    base = {
        "situation": "", "clear": True, "question": "", "task": "deliver medicine", "setting": "indoor", "needs_lift": True, "carries": False,
        "load_kg": None, "budget_rm": None, "deadline_weeks": None, "languages": [],
    }
    return {**base, **changes}


def pick(product_id, fit="strong", reason="Made for this."):
    return {"id": product_id, "fit": fit, "reason": reason}


def test_catalogue():
    products = load_catalogue()
    assert len(products) == 18
    assert {product.id for product in products if product.lift} == {"P01", "P02", "P08", "P11", "P12"}
    assert prices("80k-120k") == [80000, 120000]
    assert prices("20k-60k per site") == [20000, 60000]


@pytest.mark.parametrize(
    "product_id, changes, expected",
    [
        ("P03", {}, ["can't use lifts"]),
        ("P01", {}, []),
        ("P15", {}, []),
        ("P01", {"load_kg": 60}, ["carries up to 30 kg"]),
        ("P04", {"needs_lift": False, "load_kg": 5}, ["not made to carry loads"]),
        ("P07", {"needs_lift": False}, ["made for outdoor use"]),
        ("P13", {"needs_lift": False, "setting": "outdoor"}, []),
        ("P02", {"budget_rm": 100000}, ["starts above the budget (RM 150k-220k)"]),
        ("P02", {"deadline_weeks": 4}, ["takes 10 weeks to arrive"]),
        ("P08", {"languages": ["BM", "EN"]}, ["doesn't support BM"]),
    ],
)
def test_problems_found_in_code(product_id, changes, expected):
    product = next(product for product in load_catalogue() if product.id == product_id)
    assert problems(product, need(**changes), "en") == expected


def test_product_with_a_problem_can_not_be_first(client, public, ai):
    ai.replies["need"] = need()
    ai.replies["recommend"] = {"picks": [pick("P03", reason="It uses lifts."), pick("P01"), pick("P02", "partial")]}
    result = client.post("/recommend", headers=public, json={"need": HOSPITAL}).json()
    assert [(item["id"], item["fit"]) for item in result["picks"]] == [("P01", "strong"), ("P02", "partial"), ("P03", "weak")]
    assert result["picks"][2]["problems"] == ["can't use lifts"]
    assert result["picks"][2]["reason"] == "Made for: Food tray delivery in canteens and restaurants."


def test_made_up_products_and_numbers_are_removed(client, public, ai):
    ai.replies["need"] = need()
    ai.replies["recommend"] = {"picks": [pick("P99"), pick("P01", reason="It carries 500 kg."), pick("P01"), pick("P02", reason="It carries 150 kg and costs from RM 150,000.")]}
    picks = client.post("/recommend", headers=public, json={"need": HOSPITAL}).json()["picks"]
    assert len({item["id"] for item in picks}) == 3
    assert "500" not in picks[0]["reason"]
    assert picks[1]["reason"] == "It carries 150 kg and costs from RM 150,000."
    assert picks[2]["fit"] == "weak"


def test_only_one_clarifying_question(client, public, ai):
    ai.replies["need"] = need(clear=False, question="What should it do?", task="")
    ai.replies["recommend"] = {"picks": [pick("P04"), pick("P05"), pick("P16")]}
    first = client.post("/recommend", headers=public, json={"need": "We need a robot"}).json()
    assert (first["outcome"], first["answer"]) == ("clarify", "What should it do?")
    second = client.post("/recommend", headers=public, json={"need": "We need a robot", "asked": first["answer"], "reply": "not sure"}).json()
    assert second["outcome"] == "recommended"


def test_something_that_cannot_carry_comes_after_a_delivery_robot(client, public, ai):
    ai.replies["need"] = need(carries=True)
    ai.replies["recommend"] = {"picks": [pick("P01"), pick("P12", "partial"), pick("P02", "weak")]}
    picks = client.post("/recommend", headers=public, json={"need": "Deliver medicine across 3 floors"}).json()["picks"]
    assert [(p["id"], p["fit"]) for p in picks] == [("P01", "strong"), ("P02", "weak"), ("P12", "weak")]
    assert picks[2]["problems"] == ["not made to carry loads"]


def test_no_question_when_the_job_is_known(client, public, ai):
    ai.replies["need"] = need(clear=False, question="Which computer?", task="teach coding")
    ai.replies["recommend"] = {"picks": [pick("P18"), pick("P14"), pick("P11")]}
    assert client.post("/recommend", headers=public, json={"need": "Our school wants to teach coding"}).json()["outcome"] == "recommended"


def test_catalogue_reasons_follow_the_language(client, public, ai):
    ai.replies["need"] = need()
    ai.replies["recommend"] = {"picks": [pick("P01", reason="Sesuai untuk hospital."), pick("P02", "partial", "Boleh guna lif."), pick("P03")]}
    picks = client.post("/recommend", headers=public, json={"need": "Kami perlu menghantar ubat di hospital."}).json()["picks"]
    assert picks[2]["reason"] == "Dibuat untuk: penghantaran dulang makanan di kantin dan restoran."
    assert picks[2]["problems"] == ["tidak boleh menggunakan lif"]


def test_every_product_has_a_malay_use_case():
    products = load_catalogue()
    assert all(made_for(product, "ms") != f"Dibuat untuk: {product.use_case}." for product in products)


@pytest.mark.parametrize("budget, noted", [(45000, True), (50000, False), (None, False), (30000, False)])
def test_price_range_that_can_pass_the_budget_is_noted(budget, noted):
    tray_robot = next(product for product in load_catalogue() if product.id == "P03")
    assert bool(budget_note(tray_robot, need(budget_rm=budget), "en")) == noted


@pytest.mark.parametrize(
    "text, fit",
    [("Wad hospital perlu dinyahkuman selepas pesakit keluar.", "strong"), ("Wad hospital perlu dinyahkuman. Robot mesti bercakap Bahasa Melayu.", "weak")],
)
def test_language_counts_only_when_the_visitor_mentions_one(client, public, ai, text, fit):
    ai.replies["need"] = need(task="disinfect ward", needs_lift=False, languages=["BM"])
    ai.replies["recommend"] = {"picks": [pick("P12"), pick("P10", "weak"), pick("P11", "weak")]}
    picks = client.post("/recommend", headers=public, json={"need": text}).json()["picks"]
    assert next(row["fit"] for row in picks if row["id"] == "P12") == fit


def test_robots_never_climb_stairs(client, public, ai):
    ai.replies["need"] = need()
    ai.replies["recommend"] = {"picks": [pick("P01", reason="It can climb stairs."), pick("P02"), pick("P12", "weak")]}
    picks = client.post("/recommend", headers=public, json={"need": HOSPITAL}).json()["picks"]
    assert picks[0]["reason"] == "Made for: Medicine and specimen delivery in hospitals with locked drawers."


@pytest.mark.parametrize(
    "product_id, reason, wrong",
    [
        ("P04", "Robot ini menyokong bahasa Mandarin dan Tamil, serta boleh naik lif.", True),
        ("P04", "Robot ini menyambut pelawat, tetapi tidak boleh naik lif.", False),
        ("P01", "It has locked drawers, and can ride lifts to reach all three floors.", False),
        ("P01", "It has locked drawers but cannot use lifts.", True),
        ("P05", "It answers questions but cannot move or ride lifts.", False),
        ("P04", "It greets visitors in lobbies.", False),
    ],
)
def test_reason_must_agree_with_the_catalogue_about_lifts(product_id, reason, wrong):
    product = next(product for product in load_catalogue() if product.id == product_id)
    assert false_claim(reason, product) == wrong
