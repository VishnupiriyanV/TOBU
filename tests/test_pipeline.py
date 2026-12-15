"""Tests for the indexing pipeline's own logic: queue order, partial saves, keyword
queries, chapter terms, slide linking, captions and on-screen text.

No ML models needed: run with `.venv/bin/python -m pytest tests`.
"""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import types

import pytest

sys.modules.setdefault("lancedb", types.ModuleType("lancedb"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "search_and_index"))
import sql_database as db  # noqa: E402
import vocabulary  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    db.DATABASE_PATH = str(tmp_path / "test.db")
    db.THUMBNAIL_PATH = str(tmp_path / "thumbs")
    db.lancedb.connect = lambda p: (_ for _ in ()).throw(RuntimeError("no vector store in tests"))
    db.initialize_db()
    db._on_disk = os.path.exists
    yield


# ── Queue ──
def test_slides_and_notes_are_indexed_before_lectures():
    db.enqueue_job(os.path.abspath("/c/ML/lecture1.mp4"), "video")
    db.enqueue_job(os.path.abspath("/c/ML/lecture2.mp4"), "video")
    db.enqueue_job(os.path.abspath("/c/ML/slides.pdf"), "pdf")
    db.enqueue_job(os.path.abspath("/c/ML/notes.md"), "note")
    order = [db.fetch_next_job()["file_path"] for _ in range(4)]
    assert order[:2] == [os.path.abspath("/c/ML/slides.pdf"), os.path.abspath("/c/ML/notes.md")]
    assert order[2:] == [os.path.abspath("/c/ML/lecture1.mp4"), os.path.abspath("/c/ML/lecture2.mp4")]


def test_course_files_newest_first_and_skips_hidden(tmp_path):
    course = tmp_path / "course"
    (course / ".git").mkdir(parents=True)
    old, new = course / "week1.mp4", course / "week9.mp4"
    for i, f in enumerate([old, new, course / "notes.md", course / ".hidden.mp4", course / ".git" / "x.pdf", course / "photo.jpg"]):
        f.write_text("x")
        os.utime(f, (1000 + i, 1000 + i))
    names = [os.path.basename(p) for p in db.course_files(str(course))]
    assert names == ["notes.md", "week9.mp4", "week1.mp4"]


def test_audio_files_are_their_own_kind():
    assert db._source_type_for("/c/rec.m4a") == "audio"
    assert db._source_type_for("/c/rec.mp3") == "audio"
    assert db._source_type_for("/c/lec.mp4") == "video"


# ── Partial saves ──
def _hash(path):
    with sqlite3.connect(db.DATABASE_PATH) as c:
        return c.execute("SELECT file_hash, status FROM media_files WHERE file_path = ?", (path,)).fetchone()


def test_partial_save_is_searchable_but_indexed_again(tmp_path):
    lecture = tmp_path / "l1.mp4"
    lecture.write_bytes(b"video bytes")
    path = str(lecture)
    db.save_to_db(path, "l1.mp4", 60, [{"start": 0, "end": 5, "text": "gradient descent intro"}], partial=True)
    assert db.search_to_json("gradient descent")[0]["file_path"] == path
    file_hash, status = _hash(path)
    assert file_hash is None and status == "indexing"
    assert db.should_process(path)[0] is True  # interrupted mid-way: index it again

    db.save_to_db(path, "l1.mp4", 60, [{"start": 0, "end": 5, "text": "gradient descent intro"}])
    assert _hash(path)[1] == "indexed"
    assert db.should_process(path)[0] is False


def test_library_reports_time_left_and_searchable_so_far(tmp_path):
    path = str(tmp_path / "l1.mp4")
    open(path, "wb").write(b"x")
    job = db.enqueue_job(path, "video")[0]
    db.update_job_status(job, "running", stage="transcribing", progress=0.4, eta_seconds=600)
    db.save_to_db(path, "l1.mp4", 60, [{"start": 0, "end": 5, "text": "so far"}], partial=True)
    f = db.list_library()[0]["files"][0]
    assert f["eta_seconds"] == 600 and f["searchable_so_far"] is True and f["state"] == "running"



def test_file_deleted_outside_tobu_is_reported_missing(tmp_path):
    path = str(tmp_path / "gone.mp4")
    open(path, "wb").write(b"x")
    db.save_to_db(path, "gone.mp4", 60, [{"start": 0, "end": 5, "text": "hello"}])
    assert db.list_library()[0]["files"][0]["state"] == "indexed"
    os.remove(path)
    assert db.list_library()[0]["files"][0]["state"] == "missing"

# ── Keyword search ──
def test_fts_query_ranks_phrase_then_all_words():
    assert db.fts_query("gradient descent") == '"gradient descent" OR ("gradient" AND "descent")'
    assert db.fts_query("entropy") == '"entropy"*'
    assert db.fts_query("what's   x?") == '"what s x" OR ("what" AND "s" AND "x")'
    assert db.fts_query("?!") is None


def test_keyword_search_finds_words_apart(tmp_path):
    p = str(tmp_path / "n.md")
    open(p, "w").write("x")
    db.save_doc_to_db(p, "n.md", [{"text": "descent uses the gradient of the loss", "page": 1}])
    assert db.search_to_json("gradient descent")


def test_screen_text_is_searchable(tmp_path):
    p = str(tmp_path / "l.mp4")
    open(p, "wb").write(b"x")
    media_id = db.save_to_db(p, "l.mp4", 60, [{"start": 0, "end": 5, "text": "hello"}])
    db.save_screen_text(media_id, [{"start": 12.0, "end": 30.0, "text": "def fib(n): return n if n < 2"}])
    hits = db.search_screen_text("fib")
    assert hits and hits[0]["start"] == 12.0


# ── Key terms (chapter titles) ──
def test_vocabulary_keeps_jargon_acronyms_and_names():
    slides = ["Eigenvalues and eigenvectors. The SVD of a matrix. Eigenvalues again.",
              "Bayes rule and the SVD. Regularisation prevents overfitting. Regularisation."]
    terms = vocabulary.extract_terms(slides)
    assert "SVD" in terms and "Eigenvalues" in terms and "Regularisation" in terms
    assert "again" not in terms and "the" not in terms


def test_capitalised_slide_titles_are_not_acronyms():
    terms = vocabulary.extract_terms(["INTRODUCTION OF LOOPS. LOOPS and the SVD. OF THE LECTURE"])
    assert "OF" not in terms and "THE" not in terms and "SVD" in terms


def test_terms_are_capped():
    text = " ".join(f"Termnumber{i} Termnumber{i}" for i in range(500))
    terms = vocabulary.extract_terms([text])
    assert len(terms) <= vocabulary.MAX_TERMS
    assert sum(len(t) + 2 for t in terms) <= vocabulary.MAX_CHARS


# ── Slide linking ──
def test_slide_moments_group_and_drop_flashes():
    np = pytest.importorskip("numpy")
    sys.modules.pop("visual_engine", None)
    import slide_links
    pages = np.eye(3, dtype=np.float32)            # three distinct slides
    times = [0, 2, 4, 6, 8, 10, 12, 14]
    frames = np.array([pages[0]] * 4 + [pages[1]] + [pages[2]] * 3, dtype=np.float32)
    picks = slide_links.match_frames(frames, times, pages, [1, 2, 3])
    moments = slide_links.group_moments(picks)
    assert [(m[0], m[1], m[2]) for m in moments] == [(1, 0, 6), (3, 10, 14)]  # page 2 flashed for 2 s


def test_slide_words_link_when_picture_is_unclear():
    np = pytest.importorskip("numpy")
    import slide_links
    frames = np.zeros((2, 3), dtype=np.float32)  # camera footage: no picture match
    pages = np.eye(3, dtype=np.float32)
    screens = [(0.0, 2.0, {"bisection", "search", "interval", "halve"})]
    words = {1: {"recursion", "base", "case"}, 2: {"bisection", "search", "interval", "halve", "guess"}}
    picks = slide_links.match_frames(frames, [0, 2], pages, [1, 2, 3], screens, words)
    assert picks[0][1] == 2


# ── Captions ──
def test_srt_and_vtt(tmp_path):
    import study
    p = str(tmp_path / "Lecture 1.mp4")
    open(p, "wb").write(b"x")
    db.save_to_db(p, "Lecture 1.mp4", 100, [
        {"start": 1.5, "end": 4.25, "text": "Welcome to the course."},
        {"start": 3661.0, "end": 3662.0, "text": "An hour in."},
    ])
    study.sql_database = db
    srt, name = study.captions(p, "srt")
    assert name == "Lecture 1.srt"
    assert srt.startswith("1\n00:00:01,500 --> 00:00:04,250\nWelcome to the course.\n")
    assert "01:01:01,000 --> 01:01:02,000" in srt
    vtt, _ = study.captions(p, "vtt")
    assert vtt.startswith("WEBVTT\n\n00:00:01.500 --> 00:00:04.250")


# ── FFmpeg ──
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_duration_and_no_sound_track(tmp_path):
    import aural_engine
    silent_video = str(tmp_path / "v.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=3", silent_video], check=True)
    assert abs(aural_engine.get_duration(silent_video) - 3.0) < 0.2
    with pytest.raises(RuntimeError, match="no sound track"):
        aural_engine.extract_audio(silent_video, str(tmp_path / "a.wav"))


# ── Models ──
def test_partial_model_download_is_not_ready(tmp_path):
    import model_downloader as md
    folder = tmp_path / "m"
    (folder / ".cache" / "huggingface").mkdir(parents=True)
    (folder / "model.bin").write_bytes(b"half")
    md.MODELS["test"] = {"label": "t", "repo": "x", "path": str(folder), "mb": 1, "files": []}
    try:
        assert not md.is_ready("test")
        (folder / md.MARKER).write_text("x")
        assert md.is_ready("test")
    finally:
        md.MODELS.pop("test")


def test_download_errors_read_plainly():
    import sources
    assert "sign-in" in sources._clean_error("ERROR: [youtube] abc: Private video. Sign in if you've been granted access")
    assert "can't download from this site" in sources._clean_error("ERROR: Unsupported URL: https://example.com")


def test_gpu_failure_switches_auto_mode_to_the_fast_model():
    import model_downloader as md
    saved = dict(md._GPU)
    try:
        md._GPU["ok"] = True
        db.set_setting("transcription_quality", "auto")
        assert md.whisper_key() == "whisper_best"
        md.mark_gpu_unavailable()
        assert md.whisper_key() == "whisper_fast"
        db.set_setting("transcription_quality", "best")  # an explicit choice is kept
        assert md.whisper_key() == "whisper_best"
    finally:
        md._GPU.clear()
        md._GPU.update(saved)


def test_models_move_to_the_cpu_when_the_gpu_is_full():
    import model_downloader as md

    class Model:
        device = "cuda:0"

        def to(self, device):
            self.device = device

    def encode(m):
        if m.device.startswith("cuda"):
            raise RuntimeError("CUDA out of memory. Tried to allocate 20.00 MiB")
        return "vectors"

    saved = dict(md._GPU)
    try:
        model = Model()
        assert md.run_on_gpu_or_cpu(model, encode) == "vectors" and model.device == "cpu"
        assert md.torch_device() == "cpu"  # models loaded later start on the CPU
        with pytest.raises(ValueError):  # other errors are not hidden
            md.run_on_gpu_or_cpu(Model(), lambda m: (_ for _ in ()).throw(ValueError("bad input")))
    finally:
        md._GPU.clear()
        md._GPU.update(saved)


def test_failed_file_is_indexed_again_not_skipped(tmp_path):
    path = str(tmp_path / "slides.pdf")
    open(path, "wb").write(b"x")
    db.save_doc_to_db(path, "slides.pdf", [{"text": "hello", "page": 1}], source_type="pdf")
    assert db.should_process(path)[0] is False  # saved: unchanged
    db.forget_file_hash(path)  # what a failed job does
    assert db.should_process(path)[0] is True


def test_model_loads_on_the_cpu_when_the_gpu_is_full(monkeypatch):
    import model_downloader as md
    saved = dict(md._GPU)
    monkeypatch.setattr(md, "torch_device", lambda: "cpu" if md._GPU.get("failed") else "cuda")

    def build(device):
        if device == "cuda":
            raise RuntimeError("CUDA out of memory. Tried to allocate 20.00 MiB")
        return f"model on {device}"

    try:
        assert md.load_on_gpu_or_cpu(build) == "model on cpu"
        assert md._GPU.get("failed") is True
    finally:
        md._GPU.clear()
        md._GPU.update(saved)


def test_search_language_switch_reencodes_the_stored_text(monkeypatch):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sentence_transformers")
    import model_downloader as md
    import semantic_engine as se

    passage, summary = "el ciclo de Calvin fija el carbono", "fotosíntesis"
    tables = {"semantic_segments": pd.DataFrame({"vector": [[0.0]], "context": [passage], "text": ["x"]}),
              "summary_segments": pd.DataFrame({"vector": [[0.0]], "summary": [summary]})}

    class Table:
        def __init__(self, name):
            self.name = name

        def to_pandas(self):
            return tables[self.name].copy()

    class Store:
        def table_names(self):
            return list(tables)

        def open_table(self, name):
            return Table(name)

        def create_table(self, name, data, mode):
            assert mode == "overwrite"
            tables[name] = data

    used, ready = [], set()
    monkeypatch.setattr(se.lancedb, "connect", lambda p: Store(), raising=False)
    monkeypatch.setattr(se, "embed", lambda texts, key=None: used.append(key) or [[float(len(t))] for t in texts])
    monkeypatch.setattr(md, "is_ready", lambda key: key in ready)

    assert md.search_language() == "english" and md.indexed_semantic_key() == "semantic"
    db.set_setting("search_language", "multilingual")
    assert md.semantic_key() == "semantic_multi"
    assert not se.library_needs_reencoding()  # not downloaded yet: search keeps the English model
    assert md.indexed_semantic_key() == "semantic"

    ready.add("semantic_multi")
    assert se.library_needs_reencoding()
    assert se.reencode_library() == 2
    assert used == ["semantic_multi", "semantic_multi"]
    assert tables["semantic_segments"]["vector"].tolist() == [[float(len(passage))]]
    assert tables["summary_segments"]["vector"].tolist() == [[float(len(summary))]]
    assert md.indexed_semantic_key() == "semantic_multi" and not se.library_needs_reencoding()


def test_cancelled_language_switch_leaves_the_library_as_it_was(monkeypatch):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sentence_transformers")
    import semantic_engine as se

    frame = pd.DataFrame({"vector": [[0.0]], "context": ["a"], "text": ["a"]})
    written = []
    store = types.SimpleNamespace(table_names=lambda: ["semantic_segments"],
                                  open_table=lambda n: types.SimpleNamespace(to_pandas=frame.copy),
                                  create_table=lambda *a, **k: written.append(a))
    monkeypatch.setattr(se.lancedb, "connect", lambda p: store, raising=False)
    db.set_setting("search_language", "multilingual")
    assert se.reencode_library(cancelled=lambda: True) is None
    assert written == [] and db.get_setting("semantic_index_model") is None


def test_nvidia_card_without_cuda_libraries_downloads_them_first(monkeypatch, tmp_path):
    import model_downloader as md
    saved = dict(md._GPU)
    monkeypatch.setitem(md.MODELS, "gpu_libs", dict(md.MODELS["gpu_libs"], path=str(tmp_path / "gpu")))
    monkeypatch.setattr(md, "_load_cuda_libraries", lambda: False)
    try:
        md._GPU.clear()
        md._GPU["card"] = True
        monkeypatch.setattr(md, "_gpu_platform_tag", lambda: "win_amd64")
        assert md.needs_gpu_libs() and md.needed_keys()[0] == "gpu_libs"
        (tmp_path / "gpu").mkdir()
        (tmp_path / "gpu" / "nvidia").mkdir()  # a half-finished download is not ready
        assert not md.is_ready("gpu_libs")
        (tmp_path / "gpu" / md.MARKER).write_text("done")
        assert md.is_ready("gpu_libs")

        monkeypatch.setattr(md, "_gpu_platform_tag", lambda: None)  # macOS: nothing to download
        assert not md.needs_gpu_libs()
        md._GPU["card"] = False  # no NVIDIA card: nothing to download
        monkeypatch.setattr(md, "_gpu_platform_tag", lambda: "win_amd64")
        assert not md.needs_gpu_libs() and "gpu_libs" not in md.needed_keys()
    finally:
        md._GPU.clear()
        md._GPU.update(saved)
