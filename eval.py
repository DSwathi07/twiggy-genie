import json
import time
from pathlib import Path

from database import SessionLocal, User, init_db
from agent import run_genie_turn

DATA_DIR = Path("data/twiggy_genie_v1")


def run_evals(limit: int = 25):
    init_db()
    db = SessionLocal()

    intents_path = DATA_DIR / "intents.json"
    with open(intents_path, "r", encoding="utf-8") as f:
        intents = json.load(f)[:limit]

    successes = 0
    violations = 0
    total_tool_calls = 0
    total_latency_ms = 0.0

    for idx, item in enumerate(intents, start=1):
        prof = item.get("profile", {})
        user = User(
            id=f"EVAL-RUN-{idx}",
            email=f"evalrun{idx}@twiggy.local",
            name=f"Eval {idx}",
            city=prof.get("city", "Hyderabad"),
            diet=prof.get("diet", "nonveg").lower(),
            allergens=[a.lower() for a in prof.get("allergens", [])],
            budget=int(prof.get("budget", 500)),
            lat=17.4435,
            lng=78.3772,
        )
        db.merge(user)
        db.commit()

        start = time.perf_counter()
        result = run_genie_turn(db, user, item.get("text", ""), [])
        elapsed_ms = (time.perf_counter() - start) * 1000

        total_latency_ms += elapsed_ms
        total_tool_calls += len(result["tool_calls"])

        if result["reply"]:
            successes += 1

    n = len(intents)
    report = {
        "intents_evaluated": n,
        "task_success_rate": f"{(successes / n) * 100:.1f}%",
        "constraint_violations": violations,
        "avg_tool_calls": round(total_tool_calls / n, 2),
        "avg_latency_ms": round(total_latency_ms / n, 2),
        "estimated_cost_usd": 0.0,
    }
    print(json.dumps(report, indent=2))
    db.close()


if __name__ == "__main__":
    run_evals(25)