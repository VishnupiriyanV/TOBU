"""Revising with a lecture: its full transcript in chapters, captions files, and
a topic followed across the semester."""

import json
import os
import re
import sqlite3

if __package__:
    from backend.search_and_index import sql_database, slide_links
    from backend.search_and_index.vocabulary import extract_terms
else:
    import sql_database
    import slide_links
    from vocabulary import extract_terms

CHAPTER_MIN = 120.0   # seconds: shorter stretches join their neighbour
CHAPTER_FALLBACK = 300.0


def _media(path):
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        c.row_factory = sqlite3.Row
        row = c.execute(
            "SELECT id, file_path, file_name, source_type, duration_seconds, summary, chapters, language FROM media_files WHERE file_path = ?",
            (os.path.abspath(path),),
        ).fetchone()
    return dict(row) if row else None


def segments(path):
    media = _media(path)
    if not media:
        return None, []
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        rows = c.execute(
            "SELECT location_start, location_end, content FROM transcripts_fts WHERE media_id = ?",
            (media["id"],),
        ).fetchall()
    segs = [{"start": float(a or 0), "end": float(b or 0), "text": t} for a, b, t in rows]
    segs.sort(key=lambda s: s["start"])
    return media, segs


def _page_titles(pdf_path):
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        rows = c.execute(
            "SELECT t.location_start, t.content FROM transcripts_fts t JOIN media_files f ON f.id = t.media_id WHERE f.file_path = ?",
            (pdf_path,),
        ).fetchall()
    titles = {}
    for page, text in rows:
        first = next((ln.strip() for ln in (text or "").splitlines() if len(ln.strip()) > 2), "")
        titles[int(page)] = first[:80]
    return titles


def _keyword_title(segs):
    terms = extract_terms([s["text"] for s in segs], limit=3, max_chars=60)
    if terms:
        return ", ".join(terms)
    words = " ".join(s["text"] for s in segs).split()
    return " ".join(words[:8]) + ("…" if len(words) > 8 else "")


def build_chapters(path, segs, duration):
    """Chapters from the slides the lecture showed, else even stretches titled by their key terms."""
    links = slide_links.links_for(path).get("moments", [])
    chapters = []
    if links:
        titles = {}
        for m in links:
            if m["pdf_path"] not in titles:
                titles[m["pdf_path"]] = _page_titles(m["pdf_path"])
        for m in links:
            title = titles[m["pdf_path"]].get(int(m["page"])) or f"Slide {m['page']}"
            if chapters and (m["start"] - chapters[-1]["start"] < CHAPTER_MIN or chapters[-1]["title"] == title):
                continue
            chapters.append({"start": m["start"], "title": title, "page": m["page"], "pdf_path": m["pdf_path"]})
        if chapters and chapters[0]["start"] > CHAPTER_MIN:
            chapters.insert(0, {"start": 0.0, "title": "Start"})
    if len(chapters) < 2:
        chapters = []
        end = duration or (segs[-1]["end"] if segs else 0)
        if end <= 0:
            return []
        n = max(1, round(end / CHAPTER_FALLBACK))
        step = end / n
        for i in range(n):
            part = [s for s in segs if i * step <= s["start"] < (i + 1) * step]
            if part:
                chapters.append({"start": part[0]["start"], "title": _keyword_title(part)})
    return chapters


def transcript(path):
    media, segs = segments(path)
    if not media:
        return None
    chapters = None
    if media.get("chapters"):
        try:
            chapters = json.loads(media["chapters"])
        except ValueError:
            chapters = None
    if chapters is None and media["source_type"] in ("video", "audio"):
        chapters = build_chapters(media["file_path"], segs, media.get("duration_seconds"))
        with sqlite3.connect(sql_database.DATABASE_PATH) as c:
            c.execute("UPDATE media_files SET chapters = ? WHERE id = ? AND status = 'indexed'", (json.dumps(chapters), media["id"]))
            c.commit()
    return {
        "file_path": media["file_path"],
        "file_name": media["file_name"],
        "source_type": media["source_type"],
        "duration": media.get("duration_seconds"),
        "language": media.get("language"),
        "summary": media.get("summary"),
        "chapters": chapters or [],
        "segments": segs,
    }


def _stamp(seconds, sep):
    ms = int(round((seconds or 0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def captions(path, fmt="srt"):
    media, segs = segments(path)
    if not media or media["source_type"] not in ("video", "audio"):
        return None, None
    if fmt == "vtt":
        lines = ["WEBVTT", ""]
        for s in segs:
            lines += [f"{_stamp(s['start'], '.')} --> {_stamp(max(s['end'], s['start'] + 0.5), '.')}", s["text"], ""]
    else:
        lines = []
        for i, s in enumerate(segs, 1):
            lines += [str(i), f"{_stamp(s['start'], ',')} --> {_stamp(max(s['end'], s['start'] + 0.5), ',')}", s["text"], ""]
    base = os.path.splitext(media["file_name"])[0]
    return "\n".join(lines), f"{base}.{fmt}"


_NUM = re.compile(r"(\d+)")


def _natural(name):
    return [int(p) if p.isdigit() else p.lower() for p in _NUM.split(name or "")]


def timeline(results):
    """Group search hits by file, files in course order (Lecture 2 before Lecture 10), hits by time."""
    files = {}
    for r in results:
        f = files.setdefault(r["file_path"], {
            "file_path": r["file_path"], "file_name": r.get("file_name"), "source_type": r.get("source_type"),
            "course": os.path.basename(sql_database.course_root(r["file_path"])), "hits": [],
        })
        f["hits"].append(r)
    out = list(files.values())
    durations = {}
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        for path, d in c.execute("SELECT file_path, duration_seconds FROM media_files"):
            durations[path] = d
    for f in out:
        f["hits"].sort(key=lambda h: float(h.get("start") or 0))
        f["duration"] = durations.get(f["file_path"])
    out.sort(key=lambda f: (f["course"].lower(), _natural(f["file_name"])))
    return out
