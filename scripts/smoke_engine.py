"""Starts the built engine (dist/fastapi-server) the way the desktop app does, and checks
that it really works: it answers, downloads the models, indexes a note and finds it.

The installer build runs this after PyInstaller, so a bundle that is missing a file
(it happened: the engine crashed on start while every test passed) fails the build
instead of reaching students.

    python scripts/smoke_engine.py            # the engine in dist/
    python scripts/smoke_engine.py --no-models  # start and answer only (no 1.6 GB download)

The engine keeps its data in ~/.tobu. Here HOME points at a new temporary folder,
so this never touches a real library.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BASE = "http://127.0.0.1:8000/api/v1"
NOTE = """# Week 3: Photosynthesis

The Calvin cycle fixes carbon dioxide into sugar inside the chloroplast stroma.
Rubisco is the enzyme that captures CO2. The light reactions supply ATP and NADPH.
"""


def call(method, path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())["data"]


def wait_for(what, check, seconds, engine):
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        if engine.poll() is not None:
            raise SystemExit(f"FAIL: the engine exited with code {engine.returncode} while waiting for {what}")
        try:
            result = check()
            if result:
                return result
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            last = e
        time.sleep(2)
    raise SystemExit(f"FAIL: no {what} after {seconds} s (last error: {last})")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default=os.path.join(
        ROOT, "dist", "fastapi-server", "fastapi-server" + (".exe" if os.name == "nt" else "")))
    parser.add_argument("--no-models", action="store_true", help="skip the model download and the note")
    args = parser.parse_args()
    if not os.path.exists(args.engine):
        raise SystemExit(f"FAIL: {args.engine} does not exist; build it with scripts/build_backend.py")

    home = tempfile.mkdtemp(prefix="tobu-smoke-")
    env = dict(os.environ, HOME=home, USERPROFILE=home)
    log_path = os.path.join(home, "engine.log")
    log = open(log_path, "w", encoding="utf-8", errors="replace")
    started = time.time()
    engine = subprocess.Popen([args.engine], stdout=log, stderr=subprocess.STDOUT, env=env, cwd=home)
    ok = False
    try:
        health = wait_for("answer", lambda: call("GET", "/health", timeout=5), 120, engine)
        print(f"ok   engine answers after {time.time() - started:.0f} s: {health}")
        settings = call("GET", "/system/settings")
        print(f"ok   settings: speech model {settings['speech_model']}, GPU {settings['gpu']}")
        if not args.no_models:
            call("POST", "/system/models/download")

            def models_ready():
                s = call("GET", "/system/models/status")
                if s["error"]:
                    raise SystemExit(f"FAIL: model download: {s['error']}")
                return s["ready"] and not s["downloading"]
            wait_for("models", models_ready, 1200, engine)
            print(f"ok   models downloaded after {time.time() - started:.0f} s")

            note = os.path.join(home, "photosynthesis.md")
            with open(note, "w", encoding="utf-8") as f:
                f.write(NOTE)
            job_id = call("POST", "/ingest/file", {"file_path": note})["job_id"]

            def job_done():
                job = call("GET", f"/jobs/{job_id}")
                if job["status"] == "failed":
                    raise SystemExit(f"FAIL: indexing the note failed: {job['error_message']}")
                return job["status"] == "done"
            wait_for("indexed note", job_done, 600, engine)
            print(f"ok   note indexed after {time.time() - started:.0f} s")

            # Meaning, not words: the note never says "plants" or "make food".
            hits = call("POST", "/search/hybrid", {"query": "how plants make food from carbon dioxide", "limit": 5})
            items = hits.get("items") or hits.get("results") or []
            if not any(os.path.basename(note) in json.dumps(h) for h in items):
                raise SystemExit(f"FAIL: search did not find the note: {json.dumps(hits)[:500]}")
            print("ok   search finds the note by meaning")
        ok = True
    finally:
        engine.terminate()
        try:
            engine.wait(timeout=20)
        except subprocess.TimeoutExpired:
            engine.kill()
        log.close()
        if not ok:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                print("---- engine output (last 80 lines) ----")
                print("".join(f.readlines()[-80:]))
    print("PASS: the built engine works")


if __name__ == "__main__":
    main()
