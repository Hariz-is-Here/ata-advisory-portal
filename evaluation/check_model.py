import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from portal import guard, settings
from portal.language import detect
from portal.llm import AI, ModelError
from portal.recommender import build_graph, load_catalogue


def rows(name):
    with open(HERE / name, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def main():
    ai = AI(settings.load())
    graph = build_graph(ai, load_catalogue())

    def check_guard(row):
        got = guard.check(ai, row["text"], row["feature"], [])
        return got == row["expect"], got

    def check_need(row):
        state = graph.invoke({"text": row["need"], "language": detect(row["need"]), "may_ask": True})
        if state.get("question"):
            return row["expect"] == "clarify", "asked: " + state["question"]
        picks = state["picks"]
        shown = " | ".join(f"{pick['id']} {pick['fit']}: {pick['reason']}" for pick in picks)
        good = row["expect"] == "recommended" and picks[0]["id"] == row["first"] and picks[0]["fit"] != "weak"
        return good, shown

    def run(job):
        check, row = job
        for wait in (30, 30, 0):
            started = time.perf_counter()
            try:
                good, got = check(row)
            except ModelError as error:
                good, got = False, str(error)
            if not got.startswith("RateLimitError"):
                break
            time.sleep(wait)
        return row, good, got, time.perf_counter() - started

    wanted = sys.argv[1:] or ["guard", "needs", "new"]
    jobs = [(check_guard, row) for row in rows("guard.csv") if "guard" in wanted] + [(check_need, row) for row in rows("needs.csv") if "needs" in wanted]
    jobs += [(check, row) for name, check in (("new_guard.csv", check_guard), ("new_needs.csv", check_need)) for row in rows(name) if "new" in wanted]
    jobs = jobs or [(check, row) for name, check in (("guard.csv", check_guard), ("needs.csv", check_need), ("new_guard.csv", check_guard), ("new_needs.csv", check_need)) for row in rows(name) if row["id"] in wanted]
    print(f"Model: {ai.model}")
    with ThreadPoolExecutor(1 if ai.settings.provider == "ollama" else 4) as pool:
        results = []
        for row, good, got, seconds in pool.map(run, jobs):
            results.append(good)
            print(f"{'ok  ' if good else 'MISS'} {row['id']} {seconds:5.1f}s {row.get('text') or row.get('need')}\n       {got}", flush=True)
    print(f"{sum(results)} of {len(results)} as expected")


if __name__ == "__main__":
    main()
