"""Compares text-embedding models for TOBU's meaning search, on an indexed course.

Re-embeds the course's transcript windows (3 segments, as semantic_engine does) with each
model and scores the evaluation questions, in English and in Spanish, against the human
captions (same ground truth and ±30 s window as scripts/evaluate.py). Meaning-only search,
so the difference is the model's alone.

    python scripts/compare_embeddings.py --captions data/eval --course "data/eval/MIT 6.0001" \
        --model models/all-MiniLM-L6-v2 --model models/paraphrase-multilingual-MiniLM-L12-v2
"""
import argparse
import json
import os
import sqlite3
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "backend", "search_and_index"))
import evaluate  # noqa: E402
import sql_database  # noqa: E402

GAP = 30.0


def windows(course):
    """(file_name, start, end, text) per 3-segment window of every recording in the course."""
    rows = []
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        media = c.execute(
            "SELECT id, file_name FROM media_files WHERE file_path LIKE ? AND source_type IN ('video','audio')",
            (os.path.abspath(course) + os.sep + "%",)).fetchall()
        for media_id, name in media:
            segs = sorted(
                ((float(a or 0), float(b or 0), t) for a, b, t in c.execute(
                    "SELECT location_start, location_end, content FROM transcripts_fts WHERE media_id = ?", (media_id,))),
                key=lambda s: s[0])
            for i, (start, end, _) in enumerate(segs):
                text = " ".join(s[2] for s in segs[max(0, i - 1):i + 2])
                rows.append((name, start, end, text))
    return rows


def ranks(model, rows, questions, field):
    vecs = model.encode([r[3] for r in rows], normalize_embeddings=True, batch_size=64)
    out = []
    for q in questions:
        qv = model.encode([q[field]], normalize_embeddings=True)[0]
        order = np.argsort(-(vecs @ qv))
        hits = []
        for i in order:  # one hit per moment, as the app shows them
            name, start, end, _ = rows[i]
            if any(h["file_name"] == name and abs(h["start"] - start) <= GAP for h in hits):
                continue
            hits.append({"file_name": name, "start": start, "end": end, "source_type": "video"})
            if len(hits) == 10:
                break
        out.append(evaluate.rank_of(hits, q["lecture"], q["times"]))
    return out


def main():
    from sentence_transformers import SentenceTransformer
    ap = argparse.ArgumentParser()
    ap.add_argument("--captions", required=True)
    ap.add_argument("--course", required=True)
    ap.add_argument("--model", action="append", required=True)
    args = ap.parse_args()

    questions = json.load(open(os.path.join(HERE, "eval_queries.json")))["queries"]
    for q in questions:
        q["times"] = evaluate.answer_times(evaluate.captions(os.path.join(args.captions, f"lec{q['lecture']}.vtt")), q["anchor"])
    rows = windows(args.course)
    if not rows:
        raise SystemExit("No indexed recordings in that course.")
    print(f"{len(rows)} transcript windows, {len(questions)} questions, meaning-only search\n")
    print(f"{'model':42}{'lang':>6}{'R@1':>7}{'R@5':>7}{'MRR':>7}{'index s':>9}")
    for path in args.model:
        model = SentenceTransformer(path)
        for field, lang in (("q", "en"), ("q_es", "es")):
            t = time.time()
            r = ranks(model, rows, questions, field)
            n = len(r)
            print(f"{os.path.basename(path.rstrip('/')):42}{lang:>6}"
                  f"{sum(x == 1 for x in r) / n:>7.0%}{sum(bool(x) and x <= 5 for x in r) / n:>7.0%}"
                  f"{sum(1 / x for x in r if x) / n:>7.2f}{time.time() - t:>9.1f}")


if __name__ == "__main__":
    main()
