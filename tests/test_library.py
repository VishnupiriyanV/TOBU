"""Library bookkeeping tests. Stdlib only: run with `python -m pytest tests` or `python tests/test_library.py`."""
import os
import sqlite3
import sys
import tempfile
import types

# The vector store is not needed here; stub it so the test runs without ML deps.
sys.modules.setdefault("lancedb", types.ModuleType("lancedb"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "search_and_index"))
import sql_database as db  # noqa: E402


def P(path):
    """The engine stores absolute paths; on Windows "/c/ML" becomes "D:\\c\\ML"."""
    return os.path.abspath(path)


def setup_function(_=None):
    tmp = tempfile.mkdtemp()
    db.DATABASE_PATH = os.path.join(tmp, "test.db")
    db.THUMBNAIL_PATH = os.path.join(tmp, "thumbs")
    db.lancedb.connect = lambda p: (_ for _ in ()).throw(RuntimeError("no vector store in tests"))
    db.initialize_db()
    db._on_disk = lambda p: True  # paths here are bookkeeping only, not real files


def _media(path):
    with sqlite3.connect(db.DATABASE_PATH) as c:
        c.execute(
            "INSERT INTO media_files (file_path, file_name, source_type, status) VALUES (?, ?, 'video', 'indexed')",
            (path, os.path.basename(path)),
        )


def _states():
    return {f["file_path"]: f["state"] for g in db.list_library() for f in g["files"]}


def test_nested_folders_group_under_one_course():
    db.add_course_folder(P("/c/CS229"))
    _media(P("/c/CS229/week1/l1.mp4"))
    db.enqueue_job(P("/c/CS229/week2/l2.mp4"), "video")
    assert [g["name"] for g in db.list_library()] == ["CS229"]


def test_states():
    _media(P("/c/ML/l1.mp4"))
    db.update_job_status(db.enqueue_job(P("/c/ML/l1.mp4"), "video")[0], "done")
    db.enqueue_job(P("/c/ML/slides.pdf"), "pdf")
    failed = db.enqueue_job(P("/c/ML/notes.md"), "note")[0]
    db.update_job_status(failed, "failed", error_message="boom")
    assert _states() == {P("/c/ML/l1.mp4"): "indexed", P("/c/ML/slides.pdf"): "queued", P("/c/ML/notes.md"): "failed"}


def test_removed_file_leaves_library():
    db.enqueue_job(P("/c/ML/queued.mp4"), "video")
    db.delete_file_records(P("/c/ML/queued.mp4"))
    assert _states() == {}


def test_reindex_requeues_finished_file():
    _media(P("/c/ML/l3.mp4"))
    db.update_job_status(db.enqueue_job(P("/c/ML/l3.mp4"), "video")[0], "done")
    db.delete_file_records(P("/c/ML/l3.mp4"))
    _, created = db.enqueue_job(P("/c/ML/l3.mp4"), "video")
    assert created and _states()[P("/c/ML/l3.mp4")] == "queued"


def test_remove_folder_spares_siblings():
    db.enqueue_job(P("/c/BIO/a.mp4"), "video")
    db.enqueue_job(P("/c/BIO2/b.mp4"), "video")
    db.remove_workspace_folder(P("/c/BIO"))
    assert list(_states()) == [P("/c/BIO2/b.mp4")]


def test_only_known_files_are_servable():
    db.enqueue_job(P("/c/ML/l1.mp4"), "video")
    assert db.is_known_path(P("/c/ML/l1.mp4"))
    assert not db.is_known_path("/etc/passwd")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            setup_function()
            fn()
            print("ok", name)
