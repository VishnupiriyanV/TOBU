"""What a lecture showed, not just what was said.

For each video, a frame every 2 seconds is embedded with CLIP (so "the diagram of a
neuron" finds the moment it was on screen), and frames where the picture changed are
read with OCR (so an equation or a function name on a slide becomes searchable).
Slide PDFs get a CLIP embedding per page, which lets TOBU link each slide to the
moments a lecture showed it (see slide_links.py).
"""

import os
import sys

import cv2
import lancedb
import numpy as np
from PIL import Image

if __package__:
    from backend.search_and_index.semantic_engine import VECTOR_DB_PATH
    from backend.search_and_index.model_downloader import MODEL_VISUAL_PATH, load_on_gpu_or_cpu, run_on_gpu_or_cpu
    from backend.search_and_index import ocr
else:
    from semantic_engine import VECTOR_DB_PATH
    from model_downloader import MODEL_VISUAL_PATH, load_on_gpu_or_cpu, run_on_gpu_or_cpu
    import ocr

INTERVAL_SECONDS = 2.0   # one frame every 2 seconds
ENCODE_BATCH = 32
OCR_MIN_GAP = 4.0        # read the screen at most once every 4 s
STABLE_THRESHOLD = 2.5   # change between two samples below which the screen has settled
OCR_FALLBACK_GAP = 45.0  # still read a moving screen this often, for boards filmed by a moving camera
CHANGE_THRESHOLD = 6.0   # mean pixel change (0-255) on a 64x36 grey copy that counts as a new screen

MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
if getattr(sys, 'frozen', False):
    PROJECT_ROOT = os.path.expanduser("~/.tobu")
    os.makedirs(PROJECT_ROOT, exist_ok=True)
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(MODULE_DIR, "..", ".."))
THUMBNAIL_PATH = os.path.join(PROJECT_ROOT, "data", "thumbnails")
THUMBNAIL_MAX_SIZE = (320, 320)
THUMBNAIL_QUALITY = 80

FRAMES_TABLE = "visual_frames"   # replaces the old "visual_moments" (unnormalised, no file path)
PAGES_TABLE = "slide_pages"

_visual_model = None


def get_visual_model():
    global _visual_model
    if _visual_model is None:
        if not os.path.exists(MODEL_VISUAL_PATH):
            raise RuntimeError("The vision model is not downloaded yet. Open TOBU's setup and download the models.")
        from sentence_transformers import SentenceTransformer
        _visual_model = load_on_gpu_or_cpu(
            lambda device: SentenceTransformer(MODEL_VISUAL_PATH, device=device, model_kwargs={"local_files_only": True}))
    return _visual_model


def encode_images(images):
    return run_on_gpu_or_cpu(get_visual_model(), lambda m: m.encode(images, batch_size=ENCODE_BATCH, normalize_embeddings=True, convert_to_numpy=True))


def encode_text(text):
    return run_on_gpu_or_cpu(get_visual_model(), lambda m: m.encode([text], normalize_embeddings=True, convert_to_numpy=True))[0]


def _table(db, name):
    return db.open_table(name) if name in db.table_names() else None


def _add(db, name, rows):
    if not rows:
        return
    table = _table(db, name)
    if table is None:
        db.create_table(name, data=rows)
    else:
        table.add(rows)


def clear_visual_for_media(media_id, db_path=VECTOR_DB_PATH):
    db = lancedb.connect(db_path)
    for name in (FRAMES_TABLE, PAGES_TABLE, "visual_moments"):
        table = _table(db, name)
        if table is not None:
            table.delete(f"media_id = {int(media_id)}")
    if os.path.isdir(THUMBNAIL_PATH):
        prefix = f"{media_id}_"
        for name in os.listdir(THUMBNAIL_PATH):
            if name.startswith(prefix):
                try:
                    os.remove(os.path.join(THUMBNAIL_PATH, name))
                except OSError:
                    pass


def _small_grey(rgb):
    return cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)


SAMPLE_WIDTH = 960   # wide enough for OCR to read slide text, small enough to be quick


def _video_size(video_path):
    cap = cv2.VideoCapture(video_path)
    try:
        w, h = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        fps, n = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    finally:
        cap.release()
    duration = n / fps if fps and n else 0
    return int(w or 0), int(h or 0), duration


def sample_frames(video_path, interval=INTERVAL_SECONDS):
    """Yields (timestamp, rgb, total_samples): one frame every `interval` seconds.

    FFmpeg decodes (multithreaded) and scales; OpenCV decoding every frame was the
    slowest part of indexing a lecture.
    """
    import subprocess
    if __package__:
        from backend.search_and_index.aural_engine import ffmpeg_exe
    else:
        from aural_engine import ffmpeg_exe
    w, h, duration = _video_size(video_path)
    if not w or not h:
        return
    out_w = min(SAMPLE_WIDTH, w) // 2 * 2
    out_h = int(round(h * out_w / w / 2)) * 2
    total = int(duration // interval) + 1 if duration else 0
    cmd = [ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-i", video_path, "-an",
           "-vf", f"fps=1/{interval},scale={out_w}:{out_h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=out_w * out_h * 3 * 4)
    size = out_w * out_h * 3
    index = 0
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            # fps filter picks the frame nearest the middle of each interval; label it by its start
            yield round(index * interval, 2), np.frombuffer(buf, np.uint8).reshape(out_h, out_w, 3), total
            index += 1
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


def index_video_visually(video_path, media_id, db_path=VECTOR_DB_PATH, on_progress=None, read_screen=True):
    """Embeds frames with CLIP and reads changed screens with OCR.

    Returns the on-screen text as [{"start", "end", "text"}], one entry per distinct screen.
    """
    os.makedirs(THUMBNAIL_PATH, exist_ok=True)
    clear_visual_for_media(media_id, db_path)
    db = lancedb.connect(db_path)
    file_path = os.path.abspath(video_path)

    pending_imgs, pending_meta = [], []
    screens = []            # on-screen text, merged while it stays the same
    last_grey, last_ocr_t, prev_grey = None, -OCR_MIN_GAP, None
    use_ocr = read_screen and ocr.available()
    done = 0

    def flush():
        if not pending_imgs:
            return
        vectors = encode_images(pending_imgs)
        _add(db, FRAMES_TABLE, [
            {"vector": v.tolist(), "timestamp": float(t), "media_id": int(media_id), "file_path": file_path, "thumbnail_path": thumb}
            for v, (t, thumb) in zip(vectors, pending_meta)
        ])
        pending_imgs.clear()
        pending_meta.clear()

    for t, rgb, total in sample_frames(video_path):
        pil = Image.fromarray(rgb)
        thumb = os.path.join(THUMBNAIL_PATH, f"{media_id}_{t}.jpg")
        small = pil.copy()
        small.thumbnail(THUMBNAIL_MAX_SIZE)
        small.save(thumb, "jpeg", quality=THUMBNAIL_QUALITY)
        pending_imgs.append(small)
        pending_meta.append((t, thumb))

        if use_ocr:
            grey = _small_grey(rgb)
            changed = last_grey is None or float(np.mean(np.abs(grey - last_grey))) > CHANGE_THRESHOLD
            # Read a screen once it has settled: a slide holds still, a camera pan does not.
            # OCR costs about 2 s a frame, so reading every change took most of the indexing time.
            settled = prev_grey is not None and float(np.mean(np.abs(grey - prev_grey))) < STABLE_THRESHOLD
            prev_grey = grey
            due = settled or t - last_ocr_t >= OCR_FALLBACK_GAP
            if changed and due and t - last_ocr_t >= OCR_MIN_GAP:
                last_grey, last_ocr_t = grey, t
                text = ocr.read_text(rgb)
                if len(text) >= 12:
                    if screens and _same_text(screens[-1]["text"], text):
                        screens[-1]["end"] = t
                    else:
                        screens.append({"start": t, "end": t, "text": text})
            elif screens and t - screens[-1]["end"] <= INTERVAL_SECONDS * 3 and not changed:
                screens[-1]["end"] = t  # same screen still showing

        if len(pending_imgs) >= ENCODE_BATCH:
            flush()
        done += 1
        if on_progress and done % 50 == 0:
            on_progress(done, total)

    flush()
    for s in screens:
        s["end"] = max(s["end"], s["start"] + INTERVAL_SECONDS)
    print(f"[TOBU] Visual index for {media_id}: {done} frames, {len(screens)} screens read")
    return screens


def _words(text):
    return {w for w in text.lower().split() if len(w) > 2}


def _same_text(a, b):
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= 0.7


def index_pdf_pages(pdf_path, media_id, db_path=VECTOR_DB_PATH):
    """A CLIP embedding per slide page, used to link slides to lecture moments and for screenshot search."""
    import pymupdf as fitz
    db = lancedb.connect(db_path)
    table = _table(db, PAGES_TABLE)
    if table is not None:
        table.delete(f"media_id = {int(media_id)}")
    doc = fitz.open(pdf_path)
    images = []
    try:
        for i in range(len(doc)):
            page = doc.load_page(i)
            zoom = 448 / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
    finally:
        doc.close()
    if not images:
        return 0
    vectors = encode_images(images)
    _add(db, PAGES_TABLE, [
        {"vector": v.tolist(), "page": i + 1, "media_id": int(media_id), "file_path": os.path.abspath(pdf_path)}
        for i, v in enumerate(vectors)
    ])
    return len(images)


def _search(table_name, vector, limit, db_path=VECTOR_DB_PATH):
    db = lancedb.connect(db_path)
    table = _table(db, table_name)
    if table is None:
        return []
    rows = table.search(vector.tolist()).metric("cosine").limit(limit).to_list()
    for r in rows:
        r.pop("vector", None)
        r["similarity"] = 1.0 - float(r.pop("_distance", 1.0))
    return rows


def _merge_moments(rows, gap=10.0):
    """Neighbouring frames of one moment become one hit, at its best frame."""
    best = {}
    for r in sorted(rows, key=lambda r: -r["similarity"]):
        key = r["file_path"]
        moments = best.setdefault(key, [])
        if any(abs(m["timestamp"] - r["timestamp"]) <= gap for m in moments):
            continue
        moments.append(r)
    out = [m for ms in best.values() for m in ms]
    return sorted(out, key=lambda r: -r["similarity"])


def search_frames(query=None, image=None, limit=10, min_similarity=None):
    """Video moments whose frames match a text query or an image (PIL)."""
    if image is not None:
        vector = encode_images([image])[0]
        floor = 0.80 if min_similarity is None else min_similarity
    else:
        vector = encode_text(query)
        floor = TEXT_FLOOR if min_similarity is None else min_similarity
    rows = [r for r in _search(FRAMES_TABLE, vector, limit * 8) if r["similarity"] >= floor]
    return _merge_moments(rows)[:limit]


def search_pages(image, limit=5, min_similarity=0.80):
    vector = encode_images([image])[0]
    return [r for r in _search(PAGES_TABLE, vector, limit) if r["similarity"] >= min_similarity]


# CLIP text-to-image similarity floor, calibrated on real lecture footage.
TEXT_FLOOR = 0.28


def load_vectors(table_name, media_id, db_path=VECTOR_DB_PATH):
    """All vectors of one file, as (matrix, rows without vectors)."""
    db = lancedb.connect(db_path)
    table = _table(db, table_name)
    if table is None:
        return np.zeros((0, 512), dtype=np.float32), []
    rows = table.search().where(f"media_id = {int(media_id)}").limit(1_000_000).to_list()
    if not rows:
        return np.zeros((0, 512), dtype=np.float32), []
    matrix = np.array([r.pop("vector") for r in rows], dtype=np.float32)
    return matrix, rows
