import os
import sys
import multiprocessing

# Add project root to sys.path to allow absolute imports
PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, PROJECT_ROOT)


def _stdio_stream_available(stream):
    return stream is not None and callable(getattr(stream, "isatty", None))


def _exit_with_parent():
    """Started by the desktop app, the engine's stdin is a pipe from it. The pipe closes
    when the app exits for any reason, even one it cannot catch (kill -9, a crash), and
    then the engine exits too rather than holding port 8000 for the next launch."""
    if os.environ.get("TOBU_EXIT_WITH_PARENT") != "1" or sys.stdin is None:
        return
    import threading

    def watch():
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except Exception:
            pass
        print("[TOBU] App closed; stopping the engine.", flush=True)
        os._exit(0)

    threading.Thread(target=watch, name="exit-with-parent", daemon=True).start()


def _can_prompt_for_input():
    stdin = getattr(sys, "stdin", None)
    return _stdio_stream_available(stdin) and stdin.isatty()

if __name__ == "__main__":
    multiprocessing.freeze_support()
    
    # Import the app using absolute import
    try:
        from backend.search_and_index.api_app import app
        import uvicorn
        print("[TOBU] Launcher starting backend...")
        _exit_with_parent()

        uvicorn_kwargs = {}
        # PyInstaller/windowed launches may not have stdin/stderr streams.
        if not _stdio_stream_available(getattr(sys, "stderr", None)):
            uvicorn_kwargs["log_config"] = None
            uvicorn_kwargs["access_log"] = False

        uvicorn.run(app, host="127.0.0.1", port=8000, **uvicorn_kwargs)
    except Exception as e:
        print(f"[TOBU] Launcher Error: {e}")
        import traceback
        traceback.print_exc()
        if _can_prompt_for_input():
            input("Press Enter to close...")
