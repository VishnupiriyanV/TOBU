from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import threading

from backend.search_and_index.api_routes_system import router as system_router
from backend.search_and_index.api_routes_jobs import router as jobs_router
from backend.search_and_index.api_routes_search import router as search_router
from backend.search_and_index.api_routes_ingest import router as ingest_router
from backend.search_and_index.api_routes_media import router as media_router
from backend.search_and_index.api_routes_study import router as study_router
import os

import sys

if getattr(sys, 'frozen', False):
    # Running in a PyInstaller bundle
    import os
    PROJECT_ROOT = os.path.expanduser("~/.tobu")
    os.makedirs(PROJECT_ROOT, exist_ok=True)
else:
    # Running in a normal Python environment
    MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
    PROJECT_ROOT = os.path.abspath(os.path.join(MODULE_DIR, "..", ".."))

DEFAULT_WATCH_FOLDER = os.environ.get(
    "TOBU_WATCH_FOLDER",
    os.path.join(PROJECT_ROOT, "watch"),
)

_stop_worker = False
_watcher_observer = None

def _worker_stop_flag():
    return _stop_worker

def get_observer():
    return _watcher_observer


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _stop_worker, _watcher_observer
    _stop_worker = False
    worker_thread = None
    _watcher_observer = None

    # Start the runtime worker loop in a background daemon thread
    try:
        from backend.search_and_index import sql_database
        sql_database.initialize_db()
        from backend.search_and_index import runtime_service
        worker_thread = threading.Thread(
            target=runtime_service.worker_loop,
            kwargs={"poll_interval": 1.0, "stop_flag": _worker_stop_flag},
            daemon=True,
            name="tobu-worker",
        )
        worker_thread.start()
        print("[TOBU] Runtime worker started (background thread)")
    except Exception as e:
        print(f"[TOBU] Warning: Could not start runtime worker: {e}")
        print("[TOBU] API server running without auto-processing (install dependencies to enable)")

    try:
        from backend.search_and_index.watch import FileHandler, initial_scan
        from watchdog.observers import Observer

        watch_folder = DEFAULT_WATCH_FOLDER
        os.makedirs(watch_folder, exist_ok=True)
        _watcher_observer = Observer()
        _watcher_observer.schedule(FileHandler(), watch_folder, recursive=True)
        _watcher_observer.start()
        initial_scan(watch_folder)
        print(f"[TOBU] File watcher active on: {watch_folder}")

        # Course folders added from the Library: watch them, and pick up
        # anything added while TOBU was closed (unchanged files are skipped by hash).
        from backend.search_and_index.sql_database import get_course_folders
        for folder in get_course_folders():
            watch_course_folder(folder, scan=True)
    except Exception as e:
        print(f"[TOBU] Warning: Could not start file watcher: {e}")
        _watcher_observer = None

    yield  # App is running

    # Shutdown: signal the worker to stop
    if _watcher_observer:
        _watcher_observer.stop()
        _watcher_observer.join(timeout=5)
    _stop_worker = True
    if worker_thread and worker_thread.is_alive():
        worker_thread.join(timeout=5)
        print("[TOBU] Runtime worker stopped")


def watch_course_folder(folder, scan=False):
    """Watch a course folder for new lectures. Safe to call more than once."""
    from backend.search_and_index.watch import FileHandler, initial_scan
    if not os.path.isdir(folder):
        return
    if _watcher_observer is not None:
        watched = {os.path.abspath(w.path) for w in getattr(_watcher_observer, "watches", None) or getattr(_watcher_observer, "_watches", [])}
        if os.path.abspath(folder) not in watched:
            _watcher_observer.schedule(FileHandler(), folder, recursive=True)
    if scan:
        threading.Thread(target=initial_scan, args=(folder,), daemon=True).start()


app = FastAPI(title="TOBU Indexing API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_methods=["*"],
    allow_headers=["*"],
)

# Before the media router: its /media/{media_id} would swallow /media/transcript
app.include_router(study_router)
app.include_router(system_router)
app.include_router(jobs_router)
app.include_router(search_router)
app.include_router(ingest_router)
app.include_router(media_router)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict) and "ok" in detail and "error" in detail:
        content = detail
    else:
        content = {
            "ok": False,
            "error": {
                "code": f"http_{exc.status_code}",
                "message": str(detail)
            }
        }
    return JSONResponse(status_code=exc.status_code, content=content)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error": {
                "code": "internal_error",
                "message": "An unexpected error occurred."
            }
        }
    )

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)