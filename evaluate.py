import os
import statistics

import pytest

from parking_dude import retrieve_stuff, build_prompt, llm

K = 3
THRESHOLD = 0.45
REPORT_PATH = "evaluation_report_stage1.md"

REFUSAL_MARKERS = [
    "don't have", "do not have", "doesn't have", "does not have",
    "not contain", "no information", "cannot", "can't",
    "not available in", "not mentioned", "not provided",
    "unable to", "not in the reference",
]

GOLD = [
    {"q": "Where is Central City Parking located?",
     "source": "01_visitor_guide.txt",
     "expect": ["15 Example Avenue", "Astana"]},
    {"q": "What is the maximum vehicle height?",
     "source": "01_visitor_guide.txt",
     "expect": ["2.1"]},
    {"q": "What bus routes stop near the car park?",
     "source": "01_visitor_guide.txt",
     "expect": ["12", "24", "37"]},

    {"q": "How much does an hour of parking cost?",
     "source": "02_tariff_and_prices.txt",
     "expect": ["2.00"]},
    {"q": "What is the daily maximum price?",
     "source": "02_tariff_and_prices.txt",
     "expect": ["15.00"]},
    {"q": "What is the night rate?",
     "source": "02_tariff_and_prices.txt",
     "expect": ["6.00"]},
    {"q": "How much is a monthly pass?",
     "source": "02_tariff_and_prices.txt",
     "expect": ["200.00"]},
    {"q": "What is the discount for disabled drivers?",
     "source": "02_tariff_and_prices.txt",
     "expect": ["50"]},

    {"q": "What are the working hours on weekdays?",
     "source": "03_working_hours_and_closures.txt",
     "expect": ["06:00", "23:00"]},
    {"q": "When is the administrator's office open?",
     "source": "03_working_hours_and_closures.txt",
     "expect": ["09:00", "18:00"]},
    {"q": "Is level B2 closed for maintenance?",
     "source": "03_working_hours_and_closures.txt",
     "expect": ["2026-12-14", "2026-12-16"]},
    {"q": "What are the Christmas period opening hours?",
     "source": "03_working_hours_and_closures.txt",
     "expect": ["08:00", "18:00"]},

    {"q": "How many parking spaces are there in total?",
     "source": "04_capacity_and_availability.txt",
     "expect": ["320"]},
    {"q": "How many EV charging points are there?",
     "sources": ["04_capacity_and_availability.txt",
                 "01_visitor_guide.txt",
                 "07_mixed_faq.txt"],
     "expect": ["six", "6"]},
    {"q": "How many reservable spaces are on level B1?",
     "source": "04_capacity_and_availability.txt",
     "expect": ["50", "18"]},

    {"q": "Is there an event surcharge at the theatre gala?",
     "source": "05_announcements_and_events.txt",
     "expect": ["2.00"]},
    {"q": "What is the flat rate for New Year's Eve?",
     "source": "05_announcements_and_events.txt",
     "expect": ["10.00"]},

    {"q": "How do I apply for a monthly pass?",
     "source": "06_monthly_pass_and_corporate.txt",
     "expect": ["identity", "registration"]},
    {"q": "What discount do corporate customers get?",
     "source": "06_monthly_pass_and_corporate.txt",
     "expect": ["15"]},

    {"q": "What is the overstay penalty?",
     "source": "07_mixed_faq.txt",
     "expect": ["5.00"]},
    {"q": "How much does EV charging cost?",
     "source": "07_mixed_faq.txt",
     "expect": ["0.30"]},

    {"q": "Do you have a swimming pool?",
     "source": None, "expect": REFUSAL_MARKERS},
    {"q": "What is the Wi-Fi password?",
     "source": None, "expect": REFUSAL_MARKERS},
]


def wanted_sources(item):
    if "sources" in item:
        return item["sources"]
    if item.get("source"):
        return [item["source"]]
    return []


def base_name(path):
    return os.path.basename(path.replace("\\", "/"))


def contains_any(text, keywords):
    text = text.lower()
    return any(k.lower() in text for k in keywords)


POSITIVE = [i for i in GOLD if wanted_sources(i)]
NEGATIVE = [i for i in GOLD if not wanted_sources(i)]


def run_one(item):
    q = item["q"]
    wanted = wanted_sources(item)
    negative = not wanted

    chunks = retrieve_stuff(q, k=K, thresh=THRESHOLD)
    retrieved = [base_name(d.metadata.get("source", "")) for d, _ in chunks]

    if chunks:
        answer = llm.invoke(build_prompt(q, chunks)).content
    else:
        answer = "I don't have information about that."

    answer_ok = contains_any(answer, item["expect"])

    recall = precision = rr = 0.0
    if negative:
        recall = precision = rr = 1.0 if answer_ok else 0.0
    else:
        if any(s in retrieved for s in wanted):
            recall = 1.0

        if retrieved:
            good = sum(1 for s in retrieved if s in wanted)
            precision = good / len(retrieved)

        for rank, s in enumerate(retrieved, 1):
            if s in wanted:
                rr = 1.0 / rank
                break

    return {
        "q": q,
        "expected": wanted,
        "retrieved": retrieved,
        "answer": answer,
        "answer_ok": answer_ok,
        "negative": negative,
        "recall": recall,
        "precision": precision,
        "rr": rr,
    }


RESULTS = []


def write_report(results, path):
    n = len(results)
    n_pos = sum(1 for r in results if not r["negative"])
    n_neg = n - n_pos

    def avg(key, rows):
        return statistics.mean([r[key] for r in rows]) if rows else 0.0

    positive = [r for r in results if not r["negative"]]
    negative = [r for r in results if r["negative"]]
    misses = [r for r in results if not r["answer_ok"]]

    lines = [
        "# RAG Evaluation Report\n",
        f"Parameters: K={K}, threshold={THRESHOLD}, "
        f"embedder=nomic-embed-text, LLM=qwen2.5:7b\n",
        "\n## Summary\n",
        "| Metric | Value |",
        "|---|---|",
        f"| Queries | {n} ({n_pos} positive, {n_neg} negative) |",
        f"| Recall@{K} | {avg('recall', positive):.2%} |",
        f"| Precision@{K} | {avg('precision', positive):.2%} |",
        f"| MRR | {avg('rr', positive):.3f} |",
        f"| Negative-case pass | {avg('answer_ok', negative):.2%} |",
        f"| Answer accuracy | {avg('answer_ok', results):.2%} |",
        "\n## Per-query results\n",
        "| Question | Expected | Retrieved | R | P | RR | Ans OK |",
        "|---|---|---|---|---|---|---|",
    ]

    for r in results:
        exp = "negative" if r["negative"] else "<br>".join(r["expected"])
        got = "<br>".join(r["retrieved"]) if r["retrieved"] else "_none_"
        ok = "OK" if r["answer_ok"] else "MISS"
        lines.append(
            f"| {r['q']} | {exp} | {got} | {r['recall']:.0f} | "
            f"{r['precision']:.2f} | {r['rr']:.2f} | {ok} |"
        )

    if misses:
        lines.append("\n## Failures\n")
        for r in misses:
            exp = r["expected"] or "negative"
            lines.append(
                f"- **{r['q']}** — expected `{exp}`, "
                f"got `{r['retrieved']}`, answer: `{r['answer'][:120]}`"
            )

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\nReport written to {path}")


@pytest.mark.parametrize("item", POSITIVE, ids=lambda i: i["q"])
def test_retrieves_right_source(item):
    r = run_one(item)
    RESULTS.append(r)
    assert r["recall"] == 1.0, (
        f"expected one of {r['expected']}, got {r['retrieved']}"
    )


@pytest.mark.parametrize("item", POSITIVE, ids=lambda i: i["q"])
def test_answer_has_expected_fact(item):
    r = run_one(item)
    RESULTS.append(r)
    assert r["answer_ok"], f"none of {item['expect']} in {r['answer'][:120]!r}"


@pytest.mark.parametrize("item", NEGATIVE, ids=lambda i: i["q"])
def test_refuses_unknown_topics(item):
    r = run_one(item)
    RESULTS.append(r)
    assert r["answer_ok"], f"bot did not refuse: {r['answer'][:120]!r}"


def teardown_module(module):
    if RESULTS:
        write_report(RESULTS, REPORT_PATH)