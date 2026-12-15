"""Measures how often TOBU's search finds the right moment in a lecture.

Ground truth comes from human-made captions (MIT OCW .vtt files), never from TOBU's
own transcript, so a transcription mistake counts against TOBU instead of hiding.

    python scripts/evaluate.py --captions DIR --course "DIR/MIT 6.0001" [--api URL]

DIR holds lec1.vtt, lec2.vtt, ...; the course folder holds the indexed lectures whose
names start "Lecture 1", "Lecture 2", ... A hit counts when it is in the right lecture
within WINDOW seconds of a caption containing the anchor phrase.

Reports Recall@1, Recall@5 and MRR for hybrid search and for each of its parts.
"""
import argparse
import json
import os
import re
import urllib.request

WINDOW = 30.0
HERE = os.path.dirname(os.path.abspath(__file__))


def captions(path):
    """[(start_seconds, text)] from a WebVTT file."""
    cues = []
    for block in open(path, encoding="utf-8").read().split("\n\n"):
        m = re.search(r"(\d+):(\d+):(\d+)[.,](\d+)\s+-->", block)
        if not m:
            continue
        start = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000
        text = " ".join(l for l in block.splitlines() if "-->" not in l and not l.strip().isdigit())
        cues.append((start, text))
    return cues


def answer_times(cues, anchor):
    """Every caption time where the anchor is said. Joins neighbouring cues, since a phrase can wrap."""
    anchor = anchor.lower()
    pattern = re.compile(r"\b" + re.escape(anchor) + r"\b")
    times = []
    for i, (t, text) in enumerate(cues):
        joined = " ".join(c[1] for c in cues[i:i + 2]).lower()
        if pattern.search(joined) and (not times or t - times[-1] > 5):
            times.append(t)
    return times


def post(api, path, body):
    req = urllib.request.Request(api + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["data"]


def lecture_of(file_name):
    m = re.match(r"Lecture (\d+)", file_name or "")
    return int(m[1]) if m else None


def rank_of(hits, lecture, times):
    for i, h in enumerate(hits, 1):
        if h.get("source_type") not in ("video", "audio") or lecture_of(h.get("file_name")) != lecture:
            continue
        start, end = float(h.get("start") or 0), float(h.get("end") or h.get("start") or 0)
        if any(start - WINDOW <= t <= end + WINDOW for t in times):
            return i
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--captions", required=True)
    ap.add_argument("--course", required=True)
    ap.add_argument("--api", default="http://127.0.0.1:8000/api/v1")
    ap.add_argument("--queries", default=os.path.join(HERE, "eval_queries.json"))
    ap.add_argument("--json", help="write per-query results here")
    args = ap.parse_args()

    queries = json.load(open(args.queries))["queries"]
    cues = {}
    for q in queries:
        n = q["lecture"]
        if n not in cues:
            cues[n] = captions(os.path.join(args.captions, f"lec{n}.vtt"))
        q["times"] = answer_times(cues[n], q["anchor"])
    missing = [q["anchor"] for q in queries if not q["times"]]
    if missing:
        raise SystemExit(f"Anchors not in the captions: {missing}")

    folder = os.path.abspath(args.course)
    modes = {
        "hybrid (all signals)": {},
        "said only": {"signals": ["semantic", "keyword"]},
        "meaning only": {"signals": ["semantic"]},
        "exact words only": {"signals": ["keyword"]},
    }
    table, rows = {}, []
    for name, extra in modes.items():
        ranks = []
        for q in queries:
            hits = post(args.api, "/search/hybrid", {"query": q["q"], "limit": 10, "folders": [folder], "source_types": ["video"], **extra})["items"]
            r = rank_of(hits, q["lecture"], q["times"])
            ranks.append(r)
            rows.append({"mode": name, "query": q["q"], "rank": r, "top": [(h.get("file_name"), h.get("start")) for h in hits[:3]]})
        n = len(ranks)
        table[name] = {
            "recall@1": sum(1 for r in ranks if r == 1) / n,
            "recall@5": sum(1 for r in ranks if r and r <= 5) / n,
            "mrr": sum(1 / r for r in ranks if r) / n,
        }

    print(f"{len(queries)} questions, answer window ±{WINDOW:.0f} s, ground truth: human captions")
    print(f"{'':24}{'Recall@1':>10}{'Recall@5':>10}{'MRR':>8}")
    for name, m in table.items():
        print(f"{name:24}{m['recall@1']:>10.0%}{m['recall@5']:>10.0%}{m['mrr']:>8.2f}")
    misses = [r for r in rows if r["mode"] == "hybrid (all signals)" and not (r["rank"] and r["rank"] <= 5)]
    if misses:
        print("\nMissed in the top 5 (hybrid):")
        for r in misses:
            print(f"  {r['query']}  →  top: {r['top'][:2]}")
    if args.json:
        json.dump({"summary": table, "rows": rows}, open(args.json, "w"), indent=2)


if __name__ == "__main__":
    main()
