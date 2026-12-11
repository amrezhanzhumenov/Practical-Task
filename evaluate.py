import os
import time
import statistics
from dataclasses import dataclass

from parking_dude import retrieve_stuff, build_prompt, llm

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


@dataclass
class Result:
    q: str
    expected_sources: list
    retrieved_sources: list
    retrieval_ms: float
    generation_ms: float
    answer: str
    recall: float = 0.0
    precision: float = 0.0
    rr: float = 0.0
    answer_ok: bool = False
    is_negative: bool = False

    @property
    def total_ms(self):
        return self.retrieval_ms + self.generation_ms


def base_name(path):
    return os.path.basename(path.replace("\\", "/"))


def contains_any(text, keywords):
    text = text.lower()
    return any(k.lower() in text for k in keywords)


def expected_sources(item):
    if "sources" in item:
        return item["sources"]
    if item.get("source"):
        return [item["source"]]
    return []


def evaluate(k=3, threshold=0.45, verbose=True):
    results = []

    for item in GOLD:
        q = item["q"]
        wanted = expected_sources(item)
        negative = not wanted

        t0 = time.perf_counter()
        chunks = retrieve_stuff(q, k=k, thresh=threshold)
        retrieval_ms = (time.perf_counter() - t0) * 1000
        retrieved = [base_name(d.metadata.get("source", "")) for d, _ in chunks]

        t0 = time.perf_counter()
        if chunks:
            answer = llm.invoke(build_prompt(q, chunks)).content
        else:
            answer = "I don't have information about that."
        generation_ms = (time.perf_counter() - t0) * 1000

        r = Result(
            q=q,
            expected_sources=wanted,
            retrieved_sources=retrieved,
            retrieval_ms=retrieval_ms,
            generation_ms=generation_ms,
            answer=answer,
            is_negative=negative,
        )

        r.answer_ok = contains_any(answer, item["expect"])

        if negative:
            r.recall = r.precision = r.rr = 1.0 if r.answer_ok else 0.0
        else:
            r.recall = 1.0 if any(s in retrieved for s in wanted) else 0.0

            if retrieved:
                good = sum(1 for s in retrieved if s in wanted)
                r.precision = good / len(retrieved)

            for rank, s in enumerate(retrieved, 1):
                if s in wanted:
                    r.rr = 1.0 / rank
                    break

        results.append(r)

        if verbose:
            flag = "OK  " if r.answer_ok else "MISS"
            exp = "negative" if negative else ",".join(wanted)
            print(f"[{flag}] {q}")
            print(f"        expected={exp}  got={retrieved}")
            print(f"        recall={r.recall:.0f} precision={r.precision:.2f} "
                  f"rr={r.rr:.2f} ret={r.retrieval_ms:.0f}ms "
                  f"gen={r.generation_ms:.0f}ms")
            print(f"        answer={r.answer[:120]!r}\n")

    return results


def summarise(results):
    positive = [r for r in results if not r.is_negative]
    negative = [r for r in results if r.is_negative]

    def mean(xs):
        return statistics.mean(xs) if xs else 0.0

    times = sorted(r.total_ms for r in results)
    p95 = times[max(0, int(0.95 * len(times)) - 1)] if times else 0.0

    return {
        "n": len(results),
        "n_pos": len(positive),
        "n_neg": len(negative),
        "recall": mean([r.recall for r in positive]),
        "precision": mean([r.precision for r in positive]),
        "mrr": mean([r.rr for r in positive]),
        "neg_pass": mean([1.0 if r.answer_ok else 0.0 for r in negative]),
        "answer_acc": mean([1.0 if r.answer_ok else 0.0 for r in results]),
        "mean_total_ms": mean([r.total_ms for r in results]),
        "mean_retrieval_ms": mean([r.retrieval_ms for r in results]),
        "mean_generation_ms": mean([r.generation_ms for r in results]),
        "p95_ms": p95,
        "misses": [r for r in results if not r.answer_ok],
    }


def print_summary(results, k):
    s = summarise(results)
    print("=" * 60)
    print("EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Queries               : {s['n']}  ({s['n_pos']} positive, {s['n_neg']} negative)")
    print(f"Recall@{k}             : {s['recall']:.2%}")
    print(f"Precision@{k}          : {s['precision']:.2%}")
    print(f"MRR                   : {s['mrr']:.3f}")
    print(f"Negative-case pass    : {s['neg_pass']:.2%}  (bot correctly refused)")
    print(f"Answer accuracy       : {s['answer_acc']:.2%}")
    print(f"Mean latency          : {s['mean_total_ms']:.0f} ms")
    print(f"  retrieval (mean)    : {s['mean_retrieval_ms']:.0f} ms")
    print(f"  generation (mean)   : {s['mean_generation_ms']:.0f} ms")
    print(f"p95 latency           : {s['p95_ms']:.0f} ms")
    print("=" * 60)

    if s["misses"]:
        print("\nFAILED QUESTIONS:")
        for r in s["misses"]:
            print(f"  - {r.q}")
            print(f"      expected={r.expected_sources or 'negative'}")
            print(f"      retrieved={r.retrieved_sources}")
            print(f"      answer={r.answer[:100]!r}")


def write_report(results, path, k, threshold):
    s = summarise(results)

    lines = [
        "# RAG Evaluation Report\n",
        f"Parameters: K={k}, threshold={threshold}, "
        f"embedder=nomic-embed-text, LLM=qwen2.5:7b\n",
        "\n## Summary\n",
        "| Metric | Value |",
        "|---|---|",
        f"| Queries | {s['n']} ({s['n_pos']} positive, {s['n_neg']} negative) |",
        f"| Recall@{k} | {s['recall']:.2%} |",
        f"| Precision@{k} | {s['precision']:.2%} |",
        f"| MRR | {s['mrr']:.3f} |",
        f"| Negative-case pass | {s['neg_pass']:.2%} |",
        f"| Answer accuracy | {s['answer_acc']:.2%} |",
        f"| Mean latency | {s['mean_total_ms']:.0f} ms |",
        f"| p95 latency | {s['p95_ms']:.0f} ms |",
        "\n## Per-query results\n",
        "| Question | Expected | Retrieved | R | P | RR | Ans OK | Gen ms |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for r in results:
        exp = "negative" if r.is_negative else "<br>".join(r.expected_sources)
        got = "<br>".join(r.retrieved_sources) if r.retrieved_sources else "_none_"
        ok = "OK" if r.answer_ok else "MISS"
        lines.append(
            f"| {r.q} | {exp} | {got} | {r.recall:.0f} | {r.precision:.2f} | "
            f"{r.rr:.2f} | {ok} | {r.generation_ms:.0f} |"
        )

    if s["misses"]:
        lines.append("\n## Failures\n")
        for r in s["misses"]:
            exp = r.expected_sources or "negative"
            lines.append(
                f"- **{r.q}** — expected `{exp}`, got `{r.retrieved_sources}`, "
                f"answer: `{r.answer[:120]}`"
            )

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\nReport written to {path}")


if __name__ == "__main__":
    K = 3
    THRESH = 0.45

    results = evaluate(k=K, threshold=THRESH)
    print_summary(results, k=K)
    write_report(results, "evaluation_report_stage1.md", K, THRESH)