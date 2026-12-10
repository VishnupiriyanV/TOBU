from typing import List, Optional, Dict, Any
import os

if __package__:
    from backend.search_and_index import sql_database
else:
    import sql_database


def _get_runtime_service():
    if __package__:
        from backend.search_and_index import runtime_service as _runtime_service
    else:
        import runtime_service as _runtime_service
    return _runtime_service


def _get_raw_semantic_search():
    if __package__:
        from backend.search_and_index.semantic_engine import semantic_search as _raw_semantic_search
    else:
        from semantic_engine import semantic_search as _raw_semantic_search
    return _raw_semantic_search

#converts to api standard 
def normalize_result_item(item: Dict[Any, Any]) -> Dict[str, Any]:
    return {
        "file_name": item.get("file_name"),
        "file_path": item.get("file_path"),
        "start": item.get("start"),
        "end": item.get("end"),
        "text": item.get("text"),
        "score": item.get("score", 0.0),
        "matched_by": item.get("matched_by") or item.get("matched-by", []),
        "semantic_rank": item.get("semantic_rank"),
        "keyword_rank": item.get("keyword_rank"),
        "source_type": item.get("source_type"),
        "added_at": item.get("added_at"),
        "match_kind": item.get("match_kind") or "text",
        "has_thumbnail": bool(item.get("thumbnail")),
        "thumbnail": item.get("thumbnail"),
        "similarity": item.get("similarity"),
        "origin_url": item.get("origin_url"),
        "passage": item.get("passage"),
        "passage_start": item.get("passage_start"),
        "also_shown": bool(item.get("also_shown")),
        "screen_text": item.get("screen_text"),
        "missing": bool(item.get("file_path")) and not os.path.exists(item["file_path"]),
    }

# Semantic similarity below this is "related", not "about it". Calibrated on real lectures.
CONFIDENT_SIMILARITY = 0.45


def is_confident(item: Dict[str, Any]) -> bool:
    """A hit worth showing on a topic timeline: exact words, or close in meaning."""
    by = item.get("matched_by") or []
    if "keyword" in by or "screen" in by:
        return True
    return (item.get("similarity") or 0) >= CONFIDENT_SIMILARITY

def health_status() -> Dict[str, str]:
    try:
        sql_database.initialize_db()
        return {"status": "up", "database": "ok"}
    except Exception:
        return {"status": "error", "database": "fail"}

def get_jobs(status: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    return sql_database.list_jobs(status=status, limit=limit)

def get_job_or_none(job_id: int) -> Optional[Dict[str, Any]]:
    return sql_database.get_job(job_id)

def retry_job_by_id(job_id: int) -> bool:
    return sql_database.retry_job(job_id)

def cancel_job_by_id(job_id: int) -> bool:
    return sql_database.cancel_job(job_id)

def search_hybrid(payload: Any) -> List[Dict[str, Any]]:
    runtime_service = _get_runtime_service()
    raw_results = runtime_service.hybrid_search_rrf(
        query=payload.query,
        limit=payload.limit,
        semantic_limit=payload.semantic_limit,
        keyword_limit=payload.keyword_limit,
        k=payload.k,
        source_types=payload.source_types,
        folders=payload.folders,
        date_from=payload.date_from,
        date_to=payload.date_to,
        min_score=payload.min_score,
        signals=payload.signals,
    )
    return [normalize_result_item(r) for r in raw_results]



def search_semantic(query: str, limit: int) -> List[Dict[str, Any]]:
    raw_semantic_search = _get_raw_semantic_search()
    results = raw_semantic_search(query, limit) or []
    return [normalize_result_item(r) for r in results]

def search_keyword(query: str) -> List[Dict[str, Any]]:
    results = sql_database.search_to_json(query) or []
    return [normalize_result_item(r) for r in results]

def ingest_file(file_path: str, source_type: Optional[str] = None, max_retries: int = 3) -> Dict[str, Any]:
    source_type = source_type or sql_database._source_type_for(file_path)
    job_id, created = sql_database.enqueue_job(file_path, source_type, max_retries)
    return {"job_id": job_id, "created": created}

def ingest_folder(folder_path: str, recursive: bool = True) -> Dict[str, int]:
    folder_path = os.path.abspath(folder_path)
    sql_database.add_course_folder(folder_path)
    try:
        from backend.search_and_index.api_app import watch_course_folder
        watch_course_folder(folder_path)
    except Exception as e:  # watching is a convenience; indexing still works without it
        print(f"[TOBU] Could not watch {folder_path}: {e}")
    queued_count = 0
    skipped_count = 0
    for path in sql_database.course_files(folder_path, recursive=recursive):
        _, created = sql_database.enqueue_job(path, sql_database._source_type_for(path))
        if created: queued_count += 1
        else: skipped_count += 1

    return {"queued": queued_count, "skipped_duplicates": skipped_count}

def reindex_file(file_path: str) -> Dict[str, Any]:
    sql_database.cancel_jobs_for_path(file_path)
    sql_database.delete_file_records(file_path)
    return ingest_file(file_path)

def delete_file(file_path: str):
    sql_database.cancel_jobs_for_path(file_path)
    sql_database.delete_file_records(file_path)


def get_media_detail(media_id: int) -> Optional[Dict[str, Any]]:
    return sql_database.get_media_detail(media_id)


def get_media_segments(media_id: int, limit: int = 200) -> List[Dict[str, Any]]:
    return sql_database.get_media_segments(media_id, limit=limit)


def system_status() -> Dict[str, Any]:
    return {
        "health": health_status(),
        "db_stats": sql_database.get_db_stats(),
    }


def run_integrity_check() -> Dict[str, Any]:
    return sql_database.integrity_check()


def create_backup(label: Optional[str] = None) -> Dict[str, Any]:
    return sql_database.create_backup(label=label)

def get_onboarding_status() -> bool:
    val = sql_database.get_setting("onboarding_completed", "false")
    return val.lower() == "true"

def set_onboarding_completed(completed: bool):
    sql_database.set_setting("onboarding_completed", "true" if completed else "false")

def get_app_setting(key: str, default: Any = None) -> Any:
    return sql_database.get_setting(key, default)

def set_app_setting(key: str, value: Any):
    sql_database.set_setting(key, value)


def get_library() -> List[Dict[str, Any]]:
    return sql_database.list_library()
