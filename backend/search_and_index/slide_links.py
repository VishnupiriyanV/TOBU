"""Links each slide page to the lecture moments that showed it.

A lecture frame and a slide page are compared two ways: their CLIP picture
embeddings, and the words OCR read on screen against the words on the page.
Consecutive frames showing the same page become one moment: "slide 7 was
discussed from 23:10 to 25:40 in Lecture 4".
"""

import os
import re
import sqlite3

import numpy as np

if __package__:
    from backend.search_and_index import sql_database, visual_engine
else:
    import sql_database
    import visual_engine

PICTURE_MATCH = 0.86   # CLIP cosine between a frame and a page that counts as "showing" it
TEXT_MATCH = 0.45      # share of the screen's words found on the page
MAX_GAP = 8.0          # seconds of other frames allowed inside one moment
MIN_LENGTH = 6.0       # shorter flashes of a slide are not a moment


def _init(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS slide_links (
            pdf_path TEXT NOT NULL,
            page INTEGER NOT NULL,
            video_path TEXT NOT NULL,
            start REAL NOT NULL,
            end REAL NOT NULL,
            score REAL NOT NULL
        )"""
    )
    connection.execute("CREATE INDEX IF NOT EXISTS idx_slide_links_pdf ON slide_links(pdf_path, page)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_slide_links_video ON slide_links(video_path, start)")


_WORD = re.compile(r"[a-z0-9]{3,}")


def _words(text):
    return set(_WORD.findall((text or "").lower()))


def _page_texts(pdf_path):
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        rows = c.execute(
            "SELECT t.location_start, t.content FROM transcripts_fts t JOIN media_files f ON f.id = t.media_id WHERE f.file_path = ?",
            (pdf_path,),
        ).fetchall()
    return {int(p): _words(text) for p, text in rows}


def _screen_texts(video_path):
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        sql_database.ensure_screen_table(c)
        rows = c.execute(
            "SELECT s.t_start, s.t_end, s.content FROM screen_text s JOIN media_files f ON f.id = s.media_id WHERE f.file_path = ?",
            (video_path,),
        ).fetchall()
    return [(float(a), float(b), _words(t)) for a, b, t in rows]


def match_frames(frame_vecs, frame_times, page_vecs, page_numbers, screens=(), page_words=None):
    """For each frame, the page it shows (or None) and the match score."""
    page_words = page_words or {}
    picks = []
    sims = frame_vecs @ page_vecs.T if len(frame_vecs) and len(page_vecs) else np.zeros((len(frame_vecs), 0))
    for i, t in enumerate(frame_times):
        best_page, best_score = None, 0.0
        if sims.shape[1]:
            j = int(np.argmax(sims[i]))
            if sims[i, j] >= PICTURE_MATCH:
                best_page, best_score = page_numbers[j], float(sims[i, j])
        # Words on screen settle it when the picture is ambiguous (camera footage of a projector)
        screen = next((w for a, b, w in screens if a - 0.5 <= t <= b + 0.5), None)
        if screen and len(screen) >= 4:
            scored = [(len(screen & w) / len(screen), p) for p, w in page_words.items() if w]
            if scored:
                overlap, page = max(scored)
                if overlap >= TEXT_MATCH and (best_page is None or overlap > best_score):
                    best_page, best_score = page, max(best_score, overlap)
        picks.append((t, best_page, best_score))
    return picks


def group_moments(picks, max_gap=MAX_GAP, min_length=MIN_LENGTH):
    """Consecutive frames on the same page become [page, start, end, score] moments."""
    moments = []
    for t, page, score in picks:
        if page is None:
            continue
        last = moments[-1] if moments else None
        if last and last[0] == page and t - last[2] <= max_gap:
            last[2] = t
            last[3] = max(last[3], score)
        else:
            moments.append([page, t, t, score])
    return [m for m in moments if m[2] - m[1] + visual_engine.INTERVAL_SECONDS >= min_length]


def link_pair(pdf, video):
    """pdf, video: dicts with media_id and file_path. Returns the moments found."""
    page_vecs, page_rows = visual_engine.load_vectors(visual_engine.PAGES_TABLE, pdf["media_id"])
    frame_vecs, frame_rows = visual_engine.load_vectors(visual_engine.FRAMES_TABLE, video["media_id"])
    if not len(frame_rows):
        return []
    order = np.argsort([r["timestamp"] for r in frame_rows])
    frame_vecs = frame_vecs[order]
    times = [frame_rows[i]["timestamp"] for i in order]
    picks = match_frames(
        frame_vecs, times, page_vecs, [r["page"] for r in page_rows],
        screens=_screen_texts(video["file_path"]), page_words=_page_texts(pdf["file_path"]),
    )
    return group_moments(picks)


def _course_media(folder):
    prefix = folder.rstrip(os.sep) + os.sep
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        c.row_factory = sqlite3.Row
        rows = [dict(r) for r in c.execute(
            "SELECT id AS media_id, file_path, source_type FROM media_files WHERE status = 'indexed'"
        )]
    rows = [r for r in rows if r["file_path"].startswith(prefix)]
    return [r for r in rows if r["source_type"] == "pdf"], [r for r in rows if r["source_type"] == "video"]


def link_course_of(path):
    """Re-link every slide deck and lecture in the course that `path` belongs to."""
    folder = sql_database.course_root(path)
    pdfs, videos = _course_media(folder)
    if not pdfs or not videos:
        return 0
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        _init(c)
        for v in videos:
            c.execute("DELETE FROM slide_links WHERE video_path = ?", (v["file_path"],))
        found = 0
        for v in videos:
            for p in pdfs:
                for page, start, end, score in link_pair(p, v):
                    c.execute(
                        "INSERT INTO slide_links (pdf_path, page, video_path, start, end, score) VALUES (?, ?, ?, ?, ?, ?)",
                        (p["file_path"], page, v["file_path"], start, end + visual_engine.INTERVAL_SECONDS, score),
                    )
                    found += 1
        c.commit()
    print(f"[TOBU] Linked slides in {folder}: {found} moments")
    return found


def links_for(path):
    """For a PDF: {page: [moments]}. For a video: [moments with their page], in time order."""
    path = os.path.abspath(path)
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        _init(c)
        c.row_factory = sqlite3.Row
        if path.lower().endswith(".pdf"):
            rows = c.execute(
                "SELECT page, video_path, start, end, score FROM slide_links WHERE pdf_path = ? ORDER BY page, video_path, start",
                (path,),
            ).fetchall()
            pages = {}
            for r in rows:
                pages.setdefault(int(r["page"]), []).append({
                    "video_path": r["video_path"], "file_name": os.path.basename(r["video_path"]),
                    "start": r["start"], "end": r["end"],
                })
            return {"kind": "slides", "pages": pages}
        rows = c.execute(
            "SELECT pdf_path, page, start, end FROM slide_links WHERE video_path = ? ORDER BY start",
            (path,),
        ).fetchall()
        return {"kind": "lecture", "moments": [
            {"pdf_path": r["pdf_path"], "file_name": os.path.basename(r["pdf_path"]), "page": r["page"], "start": r["start"], "end": r["end"]}
            for r in rows
        ]}


def forget(path):
    with sqlite3.connect(sql_database.DATABASE_PATH) as c:
        _init(c)
        c.execute("DELETE FROM slide_links WHERE pdf_path = ? OR video_path = ?", (path, path))
        c.commit()
