"""Getting lectures into TOBU from where students actually have them.

- A link (YouTube, Panopto, Vimeo and the other sites yt-dlp supports) is
  downloaded into the chosen course folder, then indexed like any file. The
  original link is kept, so a result can open the source too.
- A recording made in the app arrives as audio and is saved into the course folder.
- The sample course is one MIT OpenCourseWare lecture (CC BY-NC-SA 4.0) with its slides.
"""

import os
import re
import subprocess
import threading
import time
import urllib.request
import uuid
from datetime import datetime

if __package__:
    from backend.search_and_index import sql_database
    from backend.search_and_index.aural_engine import ffmpeg_exe
else:
    import sql_database
    from aural_engine import ffmpeg_exe

_downloads = {}
_lock = threading.Lock()


def _clean_error(e):
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "").strip()
    low = msg.lower()
    if "unsupported url" in low:
        return "TOBU can't download from this site. Download the video yourself and add the file."
    if "private" in low or "sign in" in low or "login" in low or "members" in low:
        return "This video needs a sign-in, so TOBU can't download it. Download it from the site and add the file."
    if "getaddrinfo" in low or "network" in low or "timed out" in low or "connection" in low:
        return "No internet connection. Connect and try again."
    return msg.splitlines()[0][:300] if msg else "The download failed."


def _download(job_id, url, folder):
    import yt_dlp

    state = _downloads[job_id]

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            # Video and audio download one after the other; weight them 85 / 15
            part = d.get("info_dict", {}).get("vcodec", "none") == "none"
            frac = (d.get("downloaded_bytes", 0) / total) if total else 0
            state["progress"] = round((0.85 + 0.15 * frac) if part else 0.85 * frac, 3)
        elif d.get("status") == "finished":
            state["progress"] = max(state["progress"], 0.85)

    opts = {
        "format": "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/bv*[height<=720]+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": os.path.join(folder, "%(title).150B.%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "ffmpeg_location": ffmpeg_exe(),
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            state["title"] = info.get("title")
            path = info.get("requested_downloads", [{}])[0].get("filepath") or ydl.prepare_filename(info)
        path = os.path.abspath(path)
        sql_database.set_origin(path, info.get("webpage_url") or url)
        sql_database.enqueue_job(path, sql_database._source_type_for(path))
        state.update(state="done", progress=1.0, file_path=path)
    except Exception as e:
        print(f"[TOBU] Download failed for {url}: {e}")
        state.update(state="failed", error=_clean_error(e))


def start_url_download(url, folder):
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        raise ValueError("Paste a full web link, starting with https://")
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        raise ValueError("Choose a course folder to save the lecture into.")
    sql_database.add_course_folder(folder)
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _downloads[job_id] = {"id": job_id, "url": url, "folder": folder, "state": "downloading",
                              "progress": 0.0, "title": None, "file_path": None, "error": None, "started": time.time()}
    threading.Thread(target=_download, args=(job_id, url, folder), daemon=True, name="tobu-url").start()
    return _downloads[job_id]


def downloads():
    # Finished downloads drop off after a minute; the Library shows them from then on.
    now = time.time()
    with _lock:
        for k in [k for k, v in _downloads.items() if v["state"] == "done" and now - v["started"] > 60]:
            _downloads.pop(k)
        return list(_downloads.values())


def save_recording(upload_path, folder, original_name="recording.webm"):
    """Remux a browser recording (WebM/Opus) to an .ogg file in the course folder and queue it."""
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        raise ValueError("Choose a course folder to save the recording into.")
    sql_database.add_course_folder(folder)
    stem = "Recording " + datetime.now().strftime("%Y-%m-%d %H.%M")
    target, n = os.path.join(folder, stem + ".ogg"), 2
    while os.path.exists(target):  # two recordings in the same minute
        target, n = os.path.join(folder, f"{stem} ({n}).ogg"), n + 1
    proc = subprocess.run(
        [ffmpeg_exe(), "-nostdin", "-y", "-i", upload_path, "-vn", "-c:a", "copy", target],
        capture_output=True,
    )
    if proc.returncode != 0:  # not Opus: re-encode
        proc = subprocess.run(
            [ffmpeg_exe(), "-nostdin", "-y", "-i", upload_path, "-vn", "-c:a", "libopus", "-b:a", "48k", target],
            capture_output=True,
        )
    if proc.returncode != 0:
        raise RuntimeError("TOBU could not save the recording.")
    job_id, _ = sql_database.enqueue_job(target, "audio")
    return {"file_path": target, "job_id": job_id}


# ── Sample course ──
SAMPLE_FILES = [
    ("Lecture 1 - What is Computation.mp4", "https://archive.org/download/MIT6.0001F16/MIT6_0001F16_Lecture_01_300k.mp4"),
    ("Lecture 1 slides.pdf", "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/e921a690079369751bcce3e34da6c6ee_MIT6_0001F16_Lec1.pdf"),
]
SAMPLE_SOURCE = "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/"
SAMPLE_SIZE_MB = 97
_sample = {"state": "idle", "progress": 0.0, "error": None, "folder": None, "size_mb": SAMPLE_SIZE_MB}


def sample_folder():
    return os.path.join(sql_database.PROJECT_ROOT, "sample", "MIT 6.0001 Intro to Python (sample)")


def _install_sample():
    folder = sample_folder()
    os.makedirs(folder, exist_ok=True)
    try:
        sizes = []
        for name, url in SAMPLE_FILES:
            target = os.path.join(folder, name)
            if os.path.exists(target):
                continue
            tmp = target + ".part"
            req = urllib.request.Request(url, headers={"User-Agent": "TOBU"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as out:
                total = int(resp.headers.get("Content-Length") or 0)
                sizes.append(total)
                done = 0
                while True:
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total and name.endswith(".mp4"):
                        _sample["progress"] = round(0.98 * done / total, 3)
            os.replace(tmp, target)
        # Hidden: course scans skip it, so the attribution is not indexed as a note
        with open(os.path.join(folder, ".SOURCE.txt"), "w", encoding="utf-8") as f:
            f.write(
                "MIT 6.0001 Introduction to Computer Science and Programming in Python, Fall 2016.\n"
                "Ana Bell, Eric Grimson, John Guttag. MIT OpenCourseWare.\n"
                f"{SAMPLE_SOURCE}\nLicence: CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/\n"
            )
        sql_database.add_course_folder(folder)
        for path in sql_database.course_files(folder):
            sql_database.enqueue_job(path, sql_database._source_type_for(path))
        try:
            from backend.search_and_index.api_app import watch_course_folder
            watch_course_folder(folder)
        except Exception:
            pass
        _sample.update(state="ready", progress=1.0, folder=folder)
    except Exception as e:
        print(f"[TOBU] Sample course failed: {e}")
        _sample.update(state="failed", error=_clean_error(e))


def install_sample():
    if _sample["state"] != "downloading":
        _sample.update(state="downloading", progress=0.0, error=None)
        threading.Thread(target=_install_sample, daemon=True, name="tobu-sample").start()
    return dict(_sample)


def sample_status():
    return dict(_sample)
