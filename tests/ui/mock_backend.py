"""Stateful fake TOBU backend for the UI walkthrough. No ML models needed.

MODE=full (a library with two courses) | empty (no courses) | fresh (first run: onboarding)
Fixtures (a 15-minute test video, a 9-page PDF) are generated on first run into
tests/ui/.fixtures, which git ignores.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.environ.get("FIXTURES", os.path.join(HERE, ".fixtures"))
MODE = os.environ.get("MODE", "full")
os.makedirs(FIX, exist_ok=True)
LOG = open(os.path.join(FIX, "requests.log"), "a")


# ── Fixtures ──
def _pdf(path, pages=9):
    """A minimal PDF with "Slide page N" on each page, written by hand (no libraries)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for n in range(1, pages + 1):
        stream = f"BT /F1 48 Tf 72 640 Td (Slide page {n}) Tj ET".encode()
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
        content_id = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {pages} >>"
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    open(path, "wb").write(out)


def fixtures():
    pdf, mp4, thumb = (os.path.join(FIX, n) for n in ("slides.pdf", "lecture.mp4", "frame.jpg"))
    if not os.path.exists(pdf):
        _pdf(pdf)
    ff = shutil.which("ffmpeg")
    if ff and not os.path.exists(mp4):
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=900",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=900", "-c:v", "libx264", "-preset", "ultrafast",
                        "-c:a", "aac", "-shortest", mp4], check=True)
    if ff and not os.path.exists(thumb):
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180", "-frames:v", "1", thumb], check=True)
    return pdf, mp4, thumb


PDF, MP4, THUMB = fixtures()

# ── State ──
ML = "/home/student/CS229 Machine Learning"
BIO = "/home/student/BIO101"


def f(name, kind, state, folder=ML, **kw):
    d = {"file_path": f"{folder}/{name}", "file_name": name, "source_type": kind, "state": state,
         "job_id": abs(hash(name)) % 1000, "eta_seconds": None, "searchable_so_far": False, "origin_url": None}
    d.update(kw)
    return d


LIB = [] if MODE != "full" else [
    {"folder": ML, "name": "CS229 Machine Learning", "files": [
        f("Lecture 04 - Gradient Descent.mp4", "video", "indexed", duration_seconds=900,
          origin_url="https://www.youtube.com/watch?v=abc"),
        f("Lecture 05 - Backpropagation.mp4", "video", "running", stage="transcribing", progress=0.45,
          duration_seconds=4410, eta_seconds=1500, searchable_so_far=True),
        f("Week 4 slides.pdf", "pdf", "indexed"),
        f("Office hours.m4a", "audio", "indexed", duration_seconds=1800),
        f("exam-notes.md", "note", "queued")]},
    {"folder": BIO, "name": "BIO101", "files": [
        f("Cell respiration.mp4", "video", "indexed", duration_seconds=3000, folder=BIO),
        f("broken.mkv", "video", "failed", error_message="This file has no sound track, so there is nothing to transcribe.", folder=BIO),
        f("Old recap.mp4", "video", "missing", folder=BIO)]}]
ONB = MODE != "fresh"
MODEL_SIZES = {"semantic": 88, "visual": 579, "summarizer": 441, "whisper_fast": 464}
MODELS = {k: {"label": {"semantic": "Search model", "visual": "Vision model", "summarizer": "Summary model"}.get(k, "Speech model"),
              "ready": MODE != "fresh", "bytes": 0, "total": mb * 2**20} for k, mb in MODEL_SIZES.items()}
DL = {"running": False, "current": None, "error": None, "fail_once": MODE == "fresh"}
SETTINGS = {"transcription_quality": "auto", "gpu": False, "speech_model": "whisper_fast",
            "search_language": "english", "search_language_ready": True}
DOWNLOADS = []
SAMPLE = {"state": "idle", "progress": 0.0, "error": None, "size_mb": 97}

LEC = f"{ML}/Lecture 04 - Gradient Descent.mp4"
SLIDES = f"{ML}/Week 4 slides.pdf"
HITS = [
    {"file_name": "Lecture 04 - Gradient Descent.mp4", "file_path": LEC, "start": 751, "end": 790, "match_kind": "text",
     "text": "So the idea of gradient descent is that we take a small step in the direction of steepest descent, and the learning rate controls how big that step is.",
     "score": 0.032, "source_type": "video", "matched_by": ["semantic", "keyword"], "similarity": 0.71,
     "origin_url": "https://www.youtube.com/watch?v=abc"},
    {"file_name": "Week 4 slides.pdf", "file_path": SLIDES, "start": 7, "match_kind": "text",
     "text": "Gradient descent: repeat until convergence, theta := theta - alpha * grad J(theta).",
     "score": 0.031, "source_type": "pdf", "matched_by": ["keyword"]},
    {"file_name": "Lecture 04 - Gradient Descent.mp4", "file_path": LEC, "start": 420, "end": 440, "match_kind": "shown",
     "text": "", "thumbnail": "/data/thumbnails/1_420.0.jpg", "score": 0.0175, "source_type": "video", "matched_by": ["frame"]},
    {"file_name": "exam-notes.md", "file_path": f"{ML}/exam-notes.md", "match_kind": "text",
     "text": "Remember: stochastic gradient descent uses one example per update.", "score": 0.016, "source_type": "note", "matched_by": ["semantic"], "similarity": 0.58},
    {"file_name": "Office hours.m4a", "file_path": f"{ML}/Office hours.m4a", "start": 95, "end": 110, "match_kind": "text",
     "text": "Someone asked about gradient descent with momentum.", "score": 0.0165, "source_type": "audio", "matched_by": ["semantic"], "similarity": 0.52},
    {"file_name": "Cell respiration.mp4", "file_path": f"{BIO}/Cell respiration.mp4", "start": 1220, "match_kind": "text",
     "text": "the concentration gradient across the membrane drives ATP synthase", "score": 0.008, "source_type": "video", "matched_by": ["semantic"], "similarity": 0.24},
    # The same lecture added again in a backup course, since moved: merged into the first hit
    {"file_name": "Lecture 04 - Gradient Descent.mp4", "file_path": "/home/student/ML Backup/Lecture 04 - Gradient Descent.mp4", "start": 751.2, "end": 790,
     "match_kind": "text", "text": "So the idea of gradient descent is that we take a small step.", "score": 0.0095, "source_type": "video",
     "matched_by": ["semantic"], "similarity": 0.7, "missing": True}]

SEGMENTS = [{"start": float(t), "end": float(t + 9), "text": f"Sentence at {t // 60} minutes {t % 60} seconds about descent."} for t in range(0, 900, 10)]
TRANSCRIPT = {"file_path": LEC, "file_name": "Lecture 04 - Gradient Descent.mp4", "source_type": "video", "duration": 900,
              "language": "en", "summary": "Gradient descent.", "segments": SEGMENTS,
              "chapters": [{"start": 0.0, "title": "Start"}, {"start": 300.0, "title": "The update rule"}, {"start": 700.0, "title": "Learning rates"}]}
LINKS_VIDEO = {"kind": "lecture", "moments": [
    {"pdf_path": SLIDES, "file_name": "Week 4 slides.pdf", "page": 7, "start": 740.0, "end": 800.0}]}
LINKS_PDF = {"kind": "slides", "pages": {"7": [{"video_path": LEC, "file_name": "Lecture 04 - Gradient Descent.mp4", "start": 740.0, "end": 800.0}]}}


def _model_download():
    for key, m in MODELS.items():
        if m["ready"]:
            continue
        DL["current"] = key
        for i in range(1, 5):
            time.sleep(0.15)
            m["bytes"] = m["total"] * i // 4
            if DL["fail_once"] and key == "summarizer" and i == 2:
                DL.update(fail_once=False, running=False, current=None,
                          error="No internet connection. Connect once to download the models, then TOBU works offline.")
                return
        m["ready"] = True
    DL.update(running=False, current=None)


def _url_download(d):
    for i in range(1, 6):
        time.sleep(0.2)
        d["progress"] = i / 5
    d.update(state="done", title="Lecture 06 - Neural Networks")
    LIB[0]["files"].append(f("Lecture 06 - Neural Networks.mp4", "video", "queued", origin_url=d["url"]))


def _sample():
    for i in range(1, 6):
        time.sleep(0.15)
        SAMPLE["progress"] = i / 5
    LIB.append({"folder": "/home/student/.tobu/sample/MIT 6.0001", "name": "MIT 6.0001 Intro to Python (sample)", "files": [
        f("Lecture 1 - What is Computation.mp4", "video", "queued", folder="/home/student/.tobu/sample/MIT 6.0001")]})
    SAMPLE["state"] = "ready"


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "*")

    def j(self, body, code=200):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.cors()
        self.end_headers()
        self.wfile.write(b)

    def ok(self, data):
        self.j({"ok": True, "data": data})

    def text(self, body, ctype):
        b = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.cors()
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        if "multipart" in (self.headers.get("Content-Type") or ""):
            return {"_multipart": len(raw)}
        try:
            return json.loads(raw or b"{}")
        except ValueError:
            return {}

    def log(self, method, extra=""):
        LOG.write(f"{method} {self.path} {extra}\n")
        LOG.flush()

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def serve(self, path, ctype):
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            start, end = int(m.group(1) or 0), int(m.group(2) or size - 1)
        end = min(end, size - 1)
        self.send_response(206 if rng else 200)
        self.cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(path, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def do_GET(self):
        u = urlparse(self.path)
        p, q = u.path, parse_qs(u.query)
        self.log("GET")
        fp = q.get("file_path", [""])[0]
        if p.endswith("/health"):
            return self.ok({"status": "up", "database": "ok"})
        if p.endswith("/onboarding-status"):
            return self.ok({"completed": ONB})
        if p.endswith("/library"):
            return self.ok({"folders": LIB})
        if p.endswith("/models/status"):
            return self.ok({"models": MODELS, "ready": all(m["ready"] for m in MODELS.values()),
                            "downloading": DL["running"], "current": DL["current"], "error": DL["error"]})
        if p.endswith("/system/settings"):
            return self.ok(SETTINGS)
        if p.endswith("/browse-folder"):
            return self.ok({"path": "/home/student/PHYS201"})
        if p.endswith("/browse-file"):
            return self.ok({"path": "/home/student/extra.pdf"})
        if p.endswith("/ingest/downloads"):
            return self.ok({"downloads": DOWNLOADS})
        if p.endswith("/sample/status"):
            return self.ok(SAMPLE)
        if p.endswith("/media/transcript"):
            return self.ok(dict(TRANSCRIPT, file_path=fp, file_name=os.path.basename(fp)))
        if p.endswith("/media/links"):
            return self.ok(LINKS_PDF if fp.endswith(".pdf") else LINKS_VIDEO if fp == LEC else {"kind": "lecture", "moments": []})
        if p.endswith("/media/captions"):
            return self.text("1\n00:00:00,000 --> 00:00:09,000\nSentence\n", "application/x-subrip")
        if p.endswith("/media/thumbnail"):
            return self.serve(THUMB, "image/jpeg")
        if p.endswith("/media/serve"):
            if fp.endswith(".pdf"):
                return self.serve(PDF, "application/pdf")
            return self.serve(MP4, "audio/mp4" if fp.endswith(".m4a") else "video/mp4")
        self.ok({})

    def do_DELETE(self):
        b = self.body()
        self.log("DELETE", json.dumps(b))
        if self.path.startswith("/api/v1/system/workspace-folder"):
            LIB[:] = [x for x in LIB if x["folder"] != b.get("folder_path")]
            return self.j({"success": True, "deleted": {}})
        if self.path.startswith("/api/v1/ingest/file"):
            fp = parse_qs(urlparse(self.path).query).get("file_path", [""])[0]
            for x in LIB:
                x["files"] = [y for y in x["files"] if y["file_path"] != fp]
        self.ok({})

    def do_POST(self):
        global ONB
        b = self.body()
        p = self.path
        self.log("POST", json.dumps(b))
        if p.startswith("/api/v1/search/hybrid") or p.startswith("/api/v1/search/timeline"):
            qy = b.get("query", "")
            if qy == "boom":
                return self.j({"ok": False, "error": {"code": "x", "message": "Search failed: the semantic model is not downloaded."}}, 500)
            items = [] if qy == "zzz" else HITS
            items = [h for h in items if not b.get("source_types") or h["source_type"] in b["source_types"]]
            items = [h for h in items if not b.get("folders") or any(h["file_path"].startswith(fd + "/") for fd in b["folders"])]
            if p.startswith("/api/v1/search/timeline"):
                files = {}
                for h in items:
                    if h["score"] < 0.01:
                        continue
                    files.setdefault(h["file_path"], {"file_path": h["file_path"], "file_name": h["file_name"], "source_type": h["source_type"],
                                                      "course": os.path.basename(os.path.dirname(h["file_path"])), "duration": 900, "hits": []})["hits"].append(h)
                return self.ok({"query": qy, "files": list(files.values())})
            return self.ok({"count": len(items), "items": items})
        if p.startswith("/api/v1/search/image"):
            return self.ok({"count": 2, "items": [
                dict(HITS[2], score=0.91, matched_by=["image"]),
                {"file_name": "Week 4 slides.pdf", "file_path": SLIDES, "start": 7, "text": "", "match_kind": "page", "score": 0.88, "source_type": "pdf", "matched_by": ["image"]}]})
        if p.startswith("/api/v1/ingest/folder"):
            fd = b.get("folder_path")
            name = fd.rsplit("/", 1)[-1]
            if not any(x["folder"] == fd for x in LIB):
                LIB.append({"folder": fd, "name": name, "files": [f("Lecture 01.mp4", "video", "queued", folder=fd), f("Syllabus.pdf", "pdf", "queued", folder=fd)]})
                return self.ok({"queued": 2, "skipped_duplicates": 0})
            return self.ok({"queued": 0, "skipped_duplicates": 2})
        if p.startswith("/api/v1/ingest/url"):
            if "example.com" in b.get("url", ""):
                return self.j({"ok": False, "error": {"code": "http_400", "message": "TOBU can't download from this site. Download the video yourself and add the file."}}, 400)
            d = {"id": str(len(DOWNLOADS)), "url": b["url"], "folder": b["folder_path"], "state": "downloading", "progress": 0.0, "title": None, "error": None}
            DOWNLOADS.append(d)
            threading.Thread(target=_url_download, args=(d,), daemon=True).start()
            return self.ok(d)
        if p.startswith("/api/v1/ingest/recording"):
            LIB[0]["files"].append(f("Recording 2026-12-10 10.00.ogg", "audio", "queued"))
            return self.ok({"file_path": f"{ML}/Recording 2026-12-10 10.00.ogg", "job_id": 77})
        if p.startswith("/api/v1/ingest/reindex"):
            for x in LIB:
                for y in x["files"]:
                    if y["file_path"] == b.get("file_path"):
                        y["state"] = "queued"
            return self.ok({"job_id": 9, "created": True})
        if p.startswith("/api/v1/ingest/file"):
            return self.ok({"job_id": 10, "created": True})
        if "/retry" in p:
            for x in LIB:
                for y in x["files"]:
                    if y["state"] == "failed":
                        y["state"] = "queued"
                        y.pop("error_message", None)
            return self.ok({})
        if p.endswith("/models/download"):
            if not DL["running"]:
                DL.update(running=True, error=None)
                threading.Thread(target=_model_download, daemon=True).start()
            return self.ok({"message": "Download started"})
        if p.endswith("/system/settings"):
            SETTINGS.update({k: v for k, v in b.items() if k in ("transcription_quality", "search_language")})
            if "search_language" in b:  # the real engine downloads a model, then re-encodes
                SETTINGS["search_language_ready"] = b["search_language"] == "english"
            return self.ok(SETTINGS)
        if p.endswith("/sample/install"):
            if SAMPLE["state"] != "downloading":
                SAMPLE.update(state="downloading", progress=0.0)
                threading.Thread(target=_sample, daemon=True).start()
            return self.ok(SAMPLE)
        if p.endswith("/onboarding-completed"):
            ONB = True
            return self.ok({"completed": True})
        self.ok({})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", 8000))), H).serve_forever()
