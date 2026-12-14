from datetime import datetime
import os
import sqlite3
import threading
import time
import traceback

if __package__:
    from backend.search_and_index.aural_engine import AUDIO_EXTS, VIDEO_EXTS, extract_audio, get_duration, get_file_name, transcribe_audio
    from backend.search_and_index.slide_links import link_course_of
    from backend.search_and_index.document_engine import process_pdf, process_file
    from backend.search_and_index.semantic_engine import save_to_vector_db, save_summary_vector, semantic_search
    from backend.search_and_index.sql_database import (
        forget_file_hash,
        DATABASE_PATH,
        search_screen_text,
        save_screen_text,
        course_root,
        is_job_cancelled,
        fetch_next_job,
        get_job_retries,
        increment_retry,
        requeue_job,
        reset_stale_running_jobs,
        save_to_db,
        search_to_json,
        should_process,
        update_job_status,
    )
    from backend.search_and_index.summarizer import summary_generator
    from backend.search_and_index.visual_engine import index_video_visually
else:
    from aural_engine import AUDIO_EXTS, VIDEO_EXTS, extract_audio, get_duration, get_file_name, transcribe_audio
    from slide_links import link_course_of
    from document_engine import process_pdf, process_file
    from semantic_engine import save_to_vector_db, save_summary_vector, semantic_search
    from sql_database import (
        forget_file_hash,
        DATABASE_PATH,
        search_screen_text,
        save_screen_text,
        course_root,
        is_job_cancelled,
        fetch_next_job,
        get_job_retries,
        increment_retry,
        requeue_job,
        reset_stale_running_jobs,
        save_to_db,
        search_to_json,
        should_process,
        update_job_status,
    )
    from summarizer import summary_generator
    from visual_engine import index_video_visually


class JobCancelled(Exception):
    pass


def _eta(started, done, total, after=0.0):
    """Seconds left, from the pace so far, plus a guess for the steps after this one."""
    if not done or not total or done <= 0:
        return None
    elapsed = time.monotonic() - started
    return max(0.0, elapsed / done * (total - done)) + after


def _index_recording(path, ext, current_hash, progress, cancelled):
    file_name = get_file_name(path)
    is_video = ext in VIDEO_EXTS

    progress("extract_audio", 0.05)
    audio_path = extract_audio(path)
    if not audio_path:
        raise RuntimeError("TOBU could not read the sound in this file.")

    duration = get_duration(path)
    media_id = None
    started = time.monotonic()

    def save_so_far(segments, done, total):
        # Saved without a hash: searchable now, indexed again if TOBU stops mid-way.
        nonlocal media_id
        if cancelled():
            raise JobCancelled()
        media_id = save_to_db(path, file_name, total or duration, segments, source_type="video" if is_video else "audio", partial=True) or media_id
        if media_id:
            save_to_vector_db(media_id, file_name, path, segments)
        pct = 0.10 + speech_share * (done / total if total else 0)
        progress("transcribing", pct, _eta(started, done, total, after=(total or 0) * after_speech))

    # Reading the screen takes about as long as GPU transcription, so a video's bar
    # gives it a real share and the time left includes it (about 0.12 s per second of video).
    speech_share = 0.52 if is_video else 0.75
    after_speech = 0.12 if is_video else 0.03
    stage_started = time.monotonic()
    try:
        progress("transcribing", 0.10)
        transcript, audio_seconds, language = transcribe_audio(
            audio_path, on_segments=save_so_far, every=300,
        )
    finally:
        if os.path.exists(audio_path):
            os.remove(audio_path)
    duration = duration or audio_seconds
    if cancelled():
        raise JobCancelled()

    print(f"[TOBU] Transcribed {file_name} in {time.monotonic() - stage_started:.0f} s")
    after = 0.62 if is_video else 0.85
    progress("save_sql", after)
    media_id = save_to_db(path, file_name, duration, transcript, source_type="video" if is_video else "audio",
                          current_hash=None, partial=True, language=language)
    if not media_id:
        raise RuntimeError("TOBU could not save this file's transcript.")
    progress("save_semantic_vectors", after + 0.02)
    save_to_vector_db(media_id, file_name, path, transcript)

    progress("summarizing", after + 0.04)
    summary_text = summary_generator(transcript) if transcript else ""
    if summary_text:
        save_summary_vector(media_id, file_name, summary_text)

    if is_video:
        visual_started = time.monotonic()

        def visual_progress(done, total):
            if cancelled():
                raise JobCancelled()
            progress("index_visual_frames", 0.68 + 0.31 * (done / total if total else 0), _eta(visual_started, done, total))
        progress("index_visual_frames", 0.68, (duration or 0) * 0.12 or None)
        screens = index_video_visually(path, media_id, on_progress=visual_progress)
        print(f"[TOBU] Read the screen of {file_name} in {time.monotonic() - visual_started:.0f} s")
        save_screen_text(media_id, screens)

    # Only now is the file complete: store its hash so it is skipped next time.
    save_to_db(path, file_name, duration, transcript, source_type="video" if is_video else "audio",
               summary=summary_text, current_hash=current_hash, language=language)
    if is_video:
        progress("linking_slides", 0.995)
        _link(path)
    progress("finished", 1.0)
    return "done"


def _link(path):
    try:
        link_course_of(path)
    except Exception as e:
        print(f"[TOBU] Slide linking failed for {path}: {e}")


def process_media(path, progress_cb=None, cancelled=lambda: False):
    def progress(stage, frac, eta=None):
        if progress_cb:
            progress_cb(stage, frac, eta)

    ext = os.path.splitext(path)[1].lower()
    if not os.path.exists(path):
        raise RuntimeError("The file was moved or deleted before TOBU could read it.")

    progress("checking_hash", 0.02)
    should_index, current_hash = should_process(path)
    if not should_index:
        progress("skipped_unchanged", 1.0)
        return "skipped"

    if ext in VIDEO_EXTS or ext in AUDIO_EXTS:
        return _index_recording(path, ext, current_hash, progress, cancelled)

    if ext == ".pdf":
        progress("process_pdf", 0.2)
        process_pdf(path)
        progress("linking_slides", 0.9)
        _link(path)
        progress("finished", 1.0)
        return "done"

    if ext in (".md", ".txt"):
        progress("process_text", 0.2)
        process_file(path)
        progress("finished", 1.0)
        return "done"

    raise RuntimeError(f"TOBU can't read {ext} files yet.")


def process_job(job):
    job_id = job["id"]
    path = job["file_path"]

    def job_progress(stage, frac, eta=None):
        print(f"[TOBU] Job {job_id}: {stage} ({frac:.0%})")
        update_job_status(job_id, "running", stage=stage, progress=round(frac, 4), eta_seconds=eta)

    try:
        update_job_status(job_id, "running", stage="starting", progress=0.01)
        result = process_media(path, progress_cb=job_progress, cancelled=lambda: is_job_cancelled(job_id))
        stage = "skipped_unchanged" if result == "skipped" else "finished"
        update_job_status(job_id, "done", stage=stage, progress=1.0, error_message=None)

    except JobCancelled:
        print(f"[TOBU] Job {job_id} cancelled")

    except Exception as e:
        traceback.print_exc()
        forget_file_hash(path)
        if is_job_cancelled(job_id):
            return
        increment_retry(job_id)
        retries, max_retries = get_job_retries(job_id)
        # A file with no sound track or a missing model will not fix itself on retry.
        permanent = any(s in str(e) for s in ("no sound track", "not downloaded", "can't read", "moved or deleted"))

        if retries < max_retries and not permanent:
            update_job_status(job_id, "queued", stage="retrying", progress=0.0, error_message=str(e))
            requeue_job(job_id)
        else:
            update_job_status(job_id, "failed", stage="failed", progress=0.0, error_message=str(e))


def compact_vector_store():
    """Each save adds small pieces to the vector tables; merging them halves search time
    on a 3-lecture course. Takes well under a second. Old versions are kept an hour."""
    try:
        import lancedb
        from datetime import timedelta
        try:
            from backend.search_and_index.semantic_engine import VECTOR_DB_PATH
        except ImportError:
            from semantic_engine import VECTOR_DB_PATH
        store = lancedb.connect(VECTOR_DB_PATH)
        for name in store.table_names():
            store.open_table(name).optimize(cleanup_older_than=timedelta(hours=1))
    except Exception as e:
        print(f"[TOBU] Could not compact the vector store: {e}")


def switch_search_language():
    """When the student picked another search language and its model is downloaded,
    re-encode the library with it. Runs between jobs. False only when it failed."""
    try:
        if __package__:
            from backend.search_and_index import model_downloader, semantic_engine
        else:
            import model_downloader
            import semantic_engine
        wanted = model_downloader.semantic_key()
        if wanted == model_downloader.indexed_semantic_key():
            return True
        if not model_downloader.is_ready(wanted):
            # The download started from Settings stopped (offline, TOBU closed): try again.
            threading.Thread(target=model_downloader.ensure_all_models, kwargs={"keys": [wanted]},
                             daemon=True, name="tobu-models").start()
            return False
        started = time.monotonic()
        count = semantic_engine.reencode_library()
        print(f"[TOBU] Search language switched: {count} passages re-encoded in {time.monotonic() - started:.0f} s")
        return True
    except Exception as e:
        traceback.print_exc()
        print(f"[TOBU] Could not switch the search language: {e}")
        return False


def worker_loop(poll_interval=1.0, stop_flag=None):
    reset_stale_running_jobs()
    worked = True  # compact once at start-up too
    reencode_after = 0.0  # after a failed language switch, wait 5 minutes before trying again

    while True:
        if stop_flag and stop_flag():
            break
        job = fetch_next_job()
        if job is None:
            if worked:  # the queue just emptied
                compact_vector_store()
                worked = False
            if time.monotonic() >= reencode_after:
                reencode_after = time.monotonic() + (300 if not switch_search_language() else 0)
            time.sleep(poll_interval)
            continue
        process_job(job)
        worked = True


def _result_key(item):
    file_path = os.path.abspath(item.get("file_path", ""))
    start = item.get("start")
    end = item.get("end")
    text = (item.get("text") or "").strip()
    return (item.get("match_kind") or "text", file_path, start, end, text)


def _rrf_add(scores, ranks, items, source_name, k, weight=1.0):
    for idx, item in enumerate(items, start=1):
        key = _result_key(item)
        scores[key] = scores.get(key, 0.0) + weight * (1.0 / (k + idx))
        ranks.setdefault(key, {})[source_name] = idx


def _shown_results(query, limit):
    """Moments where the query was on screen: OCR'd text first, then CLIP frame matches."""
    screen, frames = [], []
    try:
        screen = [dict(r, match_kind="shown") for r in search_screen_text(query, limit)]
    except Exception as e:
        print(f"[TOBU] Screen text search failed: {e}")
    try:
        from backend.search_and_index.visual_engine import search_frames
        for r in search_frames(query, limit=limit):
            frames.append({
                "file_path": r["file_path"], "file_name": os.path.basename(r["file_path"]),
                "start": r["timestamp"], "end": r["timestamp"] + 2.0, "text": "",
                "match_kind": "shown", "thumbnail": r.get("thumbnail_path"), "similarity": r["similarity"],
            })
    except Exception as e:
        print(f"[TOBU] Frame search skipped: {e}")
    # A frame next to an OCR hit is the same moment: keep the one with words
    kept = list(screen)
    for f in frames:
        if not any(s["file_path"] == f["file_path"] and abs(float(s["start"]) - f["start"]) <= 10 for s in screen):
            kept.append(f)
    return screen, [f for f in kept if f not in screen]


def _parse_date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).strip()
    fmts = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S")
    for fmt in fmts:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _load_meta_by_paths(file_paths):
    if not file_paths:
        return {}

    abs_paths = [os.path.abspath(p) for p in file_paths]
    placeholders = ",".join(["?"] * len(abs_paths))
    query = f"""
        SELECT m.file_path, m.source_type, m.added_at, COALESCE(m.origin_url, o.url) AS origin_url
        FROM media_files m LEFT JOIN origins o ON o.file_path = m.file_path
        WHERE m.file_path IN ({placeholders})
    """

    out = {}
    with sqlite3.connect(DATABASE_PATH) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS origins (file_path TEXT PRIMARY KEY, url TEXT NOT NULL)")
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query, tuple(abs_paths)).fetchall()
        for row in rows:
            out[os.path.abspath(row["file_path"])] = {
                "source_type": (row["source_type"] or "").lower(),
                "added_at": row["added_at"],
                "origin_url": row["origin_url"],
            }
    return out


def _passes_filters(item, source_types, folder_prefixes, date_from_dt, date_to_dt, min_score):
    if item["score"] < min_score:
        return False

    if source_types:
        if (item.get("source_type") or "").lower() not in source_types:
            return False

    if folder_prefixes:
        p = os.path.abspath(item.get("file_path", ""))
        # Match whole folder names: "/c/ML" must not match "/c/ML2/..."
        if not any(p == prefix or p.startswith(prefix.rstrip(os.sep) + os.sep) for prefix in folder_prefixes):
            return False

    added_dt = _parse_date(item.get("added_at"))
    if date_from_dt and (added_dt is None or added_dt < date_from_dt):
        return False
    if date_to_dt and (added_dt is None or added_dt > date_to_dt):
        return False

    return True


def hybrid_search_rrf(
    query,
    limit=20,
    semantic_limit=40,
    keyword_limit=40,
    k=60,
    source_types=None,
    folders=None,
    date_from=None,
    date_to=None,
    min_score=0.0,
    include_shown=True,
    signals=None,
):
    use = set(signals or ("semantic", "keyword", "screen", "frame"))
    if not include_shown:
        use -= {"screen", "frame"}
    sem_results = (semantic_search(query, semantic_limit) or []) if "semantic" in use else []
    kw_results = (search_to_json(query) or [])[:keyword_limit] if "keyword" in use else []
    screen_results, frame_results = _shown_results(query, 10) if use & {"screen", "frame"} else ([], [])
    screen_results = screen_results if "screen" in use else []
    frame_results = frame_results if "frame" in use else []

    scores = {}
    ranks = {}
    payload = {}

    _rrf_add(scores, ranks, sem_results, "semantic", k)
    _rrf_add(scores, ranks, kw_results, "keyword", k)
    # What was on screen ranks a little below what was said, so speech leads when both match
    _rrf_add(scores, ranks, screen_results, "screen", k, weight=0.8)
    _rrf_add(scores, ranks, frame_results, "frame", k, weight=0.6)

    for item in sem_results + kw_results + screen_results + frame_results:
        key = _result_key(item)
        if key not in payload:
            payload[key] = {
                "file_name": item.get("file_name"),
                "file_path": os.path.abspath(item.get("file_path", "")),
                "start": item.get("start"),
                "end": item.get("end"),
                "text": item.get("text"),
                "match_kind": item.get("match_kind") or "text",
                "thumbnail": item.get("thumbnail"),
                "similarity": item.get("similarity"),
            }

    meta_map = _load_meta_by_paths([v["file_path"] for v in payload.values()])

    normalized_source_types = set((s or "").lower() for s in (source_types or []))
    normalized_folders = [os.path.abspath(f) for f in (folders or [])]
    date_from_dt = _parse_date(date_from)
    date_to_dt = _parse_date(date_to)

    merged = []
    for key, base in payload.items():
        source_ranks = ranks.get(key, {})
        meta = meta_map.get(base["file_path"], {})

        row = {
            **base,
            "score": scores.get(key, 0.0),
            "matched_by": list(source_ranks.keys()),
            "semantic_rank": source_ranks.get("semantic"),
            "keyword_rank": source_ranks.get("keyword"),
            "source_type": meta.get("source_type"),
            "added_at": meta.get("added_at"),
            "origin_url": meta.get("origin_url"),
        }

        if _passes_filters(
            row,
            normalized_source_types,
            normalized_folders,
            date_from_dt,
            date_to_dt,
            min_score,
        ):
            merged.append(row)

    merged.sort(key=lambda x: x["score"], reverse=True)
    merged = _collapse_moments(merged)[:limit]
    _add_passages(merged)
    return merged


MOMENT_GAP = 30.0  # hits closer than this in one recording are the same moment


def _collapse_moments(rows):
    """Keeps the best hit per moment. Whisper lines are short, so one explanation
    otherwise fills the results with its neighbouring sentences.

    A screen hit whose time span holds a better speech hit folds into it: the student
    sees what was said, marked as also shown on screen.
    """
    kept = []
    for row in rows:
        start = row.get("start")
        timed = row.get("source_type") in ("video", "audio") and start is not None
        same = None
        if timed:
            s0, e0 = float(start), float(row.get("end") or start)
            for k in kept:
                if k["file_path"] != row["file_path"] or k.get("start") is None:
                    continue
                ks, ke = float(k["start"]), float(k.get("end") or k["start"])
                near = abs(ks - s0) <= MOMENT_GAP
                inside = row["match_kind"] == "shown" and s0 - 2 <= ks <= e0 + 2
                if near or inside:
                    same = k
                    break
        if same is None:
            kept.append(row)
            continue
        for source in row.get("matched_by") or []:
            if source not in same["matched_by"]:
                same["matched_by"].append(source)
        if row["match_kind"] == "shown" and same["match_kind"] == "text":
            same["also_shown"] = True
            if row.get("text") and not same.get("screen_text"):
                same["screen_text"] = row["text"]
    return kept


def _add_passages(rows, before=1, after=3, max_chars=420):
    """Speech hits read as a passage (the hit line plus its neighbours), not one fragment."""
    import sqlite3
    from backend.search_and_index.sql_database import DATABASE_PATH
    wanted = [r for r in rows if r.get("match_kind") == "text" and r.get("source_type") in ("video", "audio") and r.get("start") is not None]
    if not wanted:
        return
    try:
        with sqlite3.connect(DATABASE_PATH) as c:
            for r in wanted:
                media = c.execute("SELECT id FROM media_files WHERE file_path = ?", (r["file_path"],)).fetchone()
                if not media:
                    continue
                t = float(r["start"])
                prev = c.execute(
                    "SELECT location_start, location_end, content FROM transcripts_fts WHERE media_id = ? AND CAST(location_start AS REAL) < ? "
                    "ORDER BY CAST(location_start AS REAL) DESC LIMIT ?", (media[0], t - 0.01, before)).fetchall()
                nxt = c.execute(
                    "SELECT location_start, location_end, content FROM transcripts_fts WHERE media_id = ? AND CAST(location_start AS REAL) >= ? "
                    "ORDER BY CAST(location_start AS REAL) LIMIT ?", (media[0], t - 0.01, after + 1)).fetchall()
                segs = list(reversed(prev)) + nxt
                if not segs:
                    continue
                text = ""
                for _, _, line in segs:
                    if len(text) + len(line) > max_chars and text:
                        break
                    text = f"{text} {line.strip()}".strip()
                r["passage"] = text
                r["passage_start"] = float(segs[0][0])
                r["end"] = max(float(r.get("end") or t), float(segs[min(len(segs), before + after + 1) - 1][1] or t))
    except Exception as e:
        print(f"[TOBU] Passage lookup skipped: {e}")
