"""Builds the TOBU engine (FastAPI backend) into dist/fastapi-server with PyInstaller.

electron-builder then copies that folder into the installer (package.json: extraResources).
Models are not bundled: the app downloads the ones a computer needs on first run.

    python scripts/build_backend.py
"""
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def main():
    cmd = [sys.executable, "-m", "PyInstaller", "tobu-server.spec", "--noconfirm", "--clean",
           "--distpath", "dist", "--workpath", os.path.join("build", "pyinstaller")]
    print(" ".join(cmd), flush=True)
    env = dict(os.environ, PYTHONPATH=ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))
    subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    exe = os.path.join(ROOT, "dist", "fastapi-server", "fastapi-server" + (".exe" if os.name == "nt" else ""))
    if not os.path.exists(exe):
        sys.exit(f"Build finished but {exe} is missing")
    print(f"Built {exe}")


if __name__ == "__main__":
    main()
