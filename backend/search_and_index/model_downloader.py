# Downloads the local models TOBU needs, and reports their progress.
#
# Every model is fetched with huggingface_hub straight into its final folder,
# so the folder's size on disk is the download progress. A ".complete" marker
# is written only when a download finished, so a half-downloaded folder is
# never mistaken for a ready model.

import os
import shutil
import sys
import threading

SEMANTIC_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# For lectures in other languages, or questions asked in another language than the lecture.
# On the 30 benchmark questions (scripts/compare_embeddings.py) it finds the moment in the
# top 5 for 93% of Spanish questions (English model: 57%), but ranks it first less often in English.
MULTILINGUAL_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
VISUAL_MODEL = "sentence-transformers/clip-ViT-B-32"
SUMMARIZER_MODEL = "sshleifer/distilbart-cnn-6-6"
WHISPER_BEST_MODEL = "large-v3-turbo"    # accurate and multilingual; for machines with an NVIDIA GPU
WHISPER_FAST_MODEL = "small"             # several times faster on a CPU

MODULE_DIR = os.path.dirname(os.path.abspath(__file__))

if getattr(sys, 'frozen', False):
    PROJECT_ROOT = os.path.expanduser("~/.tobu")
    os.makedirs(PROJECT_ROOT, exist_ok=True)
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(MODULE_DIR, "..", ".."))

MODEL_DIR = os.path.join(PROJECT_ROOT, "models")
os.makedirs(MODEL_DIR, exist_ok=True)

MODEL_VISUAL_PATH = os.path.join(MODEL_DIR, "clip-ViT-B-32")
MODEL_SEMANTIC_PATH = os.path.join(MODEL_DIR, "all-MiniLM-L6-v2")
MODEL_MULTILINGUAL_PATH = os.path.join(MODEL_DIR, "paraphrase-multilingual-MiniLM-L12-v2")
MODEL_SUMMARIZER_PATH = os.path.join(MODEL_DIR, "distilbart-cnn-6-6")
MODEL_WHISPER_PATH = os.path.join(MODEL_DIR, f"whisper-{WHISPER_BEST_MODEL}")
MODEL_WHISPER_FAST_PATH = os.path.join(MODEL_DIR, f"whisper-{WHISPER_FAST_MODEL}")

MARKER = ".complete"

# Only the files each library loads: repos also hold ONNX, TF and Flax copies.
_ST_FILES = ["*.json", "*.txt", "*.safetensors", "sentencepiece.bpe.model", "1_Pooling/*.json", "2_Normalize/*", "0_CLIPModel/*.json", "0_CLIPModel/*.txt", "0_CLIPModel/*.safetensors"]
_WHISPER_FILES = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]

# Sizes measured from the downloaded folders, in MB. Used for progress only.
MODELS = {
    "semantic": {"label": "Search model", "repo": SEMANTIC_MODEL, "path": MODEL_SEMANTIC_PATH, "mb": 88, "files": _ST_FILES},
    "semantic_multi": {"label": "Search model (all languages)", "repo": MULTILINGUAL_MODEL, "path": MODEL_MULTILINGUAL_PATH, "mb": 477, "files": _ST_FILES},
    "visual": {"label": "Vision model", "repo": VISUAL_MODEL, "path": MODEL_VISUAL_PATH, "mb": 579, "files": _ST_FILES},
    "summarizer": {"label": "Summary model", "repo": SUMMARIZER_MODEL, "path": MODEL_SUMMARIZER_PATH, "mb": 441,
                   "files": ["*.json", "*.txt", "merges.txt", "vocab.json", "pytorch_model.bin"]},
    "whisper_best": {"label": "Speech model", "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "path": MODEL_WHISPER_PATH, "mb": 1545, "files": _WHISPER_FILES},
    "whisper_fast": {"label": "Speech model", "repo": f"Systran/faster-whisper-{WHISPER_FAST_MODEL}", "path": MODEL_WHISPER_FAST_PATH, "mb": 464, "files": _WHISPER_FILES},
}

_state = {"running": False, "current": None, "error": None}
_lock = threading.Lock()


_GPU = {}


def _load_cuda_libraries():
    """Loads the CUDA 12 cuBLAS/cuDNN that pip installs (nvidia-cublas-cu12, nvidia-cudnn-cu12).

    CTranslate2 needs them for GPU transcription but does not look in site-packages.
    Returns True when cuBLAS 12 can be loaded.
    """
    import ctypes
    import glob
    import site
    import sys
    roots = [os.path.join(p, "nvidia") for p in site.getsitepackages() + [site.getusersitepackages()]]
    if getattr(sys, "frozen", False):
        roots.append(os.path.join(getattr(sys, "_MEIPASS", ""), "nvidia"))
        roots.append(getattr(sys, "_MEIPASS", ""))
    if os.name == "nt":
        for root in roots:
            for d in glob.glob(os.path.join(root, "*", "bin")) + [root]:
                if os.path.isdir(d):
                    try:
                        os.add_dll_directory(d)
                    except OSError:
                        pass
                    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
        names = ["cublas64_12.dll"]
    else:
        for root in roots:
            for pattern in ("cublas/lib/libcublasLt.so.12", "cublas/lib/libcublas.so.12", "cudnn/lib/libcudnn*.so.9"):
                for lib in sorted(glob.glob(os.path.join(root, pattern))):
                    try:
                        ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)
                    except OSError:
                        pass
        names = ["libcublas.so.12"]
    for name in names:
        try:
            ctypes.CDLL(name)
            return True
        except OSError:
            continue
    return False


def has_gpu():
    """True when an NVIDIA GPU is present AND the CUDA libraries Whisper needs load."""
    if "ok" not in _GPU:
        try:
            import ctranslate2
            _GPU["ok"] = ctranslate2.get_cuda_device_count() > 0 and _load_cuda_libraries()
        except Exception:
            _GPU["ok"] = False
    return _GPU["ok"]


def mark_gpu_unavailable():
    """The GPU failed at run time (out of memory, another program using it): use the
    CPU, and in auto mode the fast model, for the rest of this session."""
    _GPU["ok"] = False
    _GPU["failed"] = True


def torch_device():
    """Where the PyTorch models (text embedder, vision model, summarizer) run."""
    if _GPU.get("failed"):
        return "cpu"
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def is_gpu_out_of_memory(error):
    text = f"{type(error).__name__} {error}".lower()
    return "out of memory" in text or "outofmemoryerror" in text


def _free_gpu():
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def load_on_gpu_or_cpu(build):
    """build(device) on the GPU if there is one; if loading runs out of GPU memory, load on the CPU."""
    device = torch_device()
    try:
        return build(device)
    except Exception as e:
        if device == "cpu" or not is_gpu_out_of_memory(e):
            raise
        print("[TOBU] GPU out of memory while loading a model; continuing on the CPU")
        mark_gpu_unavailable()
        _free_gpu()
        return build("cpu")


def run_on_gpu_or_cpu(model, call):
    """call(model) on the model's device; if the GPU runs out of memory (often another
    program is using it), move the model to the CPU for the session and run it again."""
    try:
        return call(model)
    except Exception as e:
        if not (str(getattr(model, "device", "")).startswith("cuda") and is_gpu_out_of_memory(e)):
            raise
        print(f"[TOBU] GPU out of memory ({type(model).__name__}); continuing on the CPU")
        mark_gpu_unavailable()
        model.to("cpu")
        _free_gpu()
        return call(model)


def whisper_key():
    """Which speech model this machine uses: the setting, else best with a GPU, fast without."""
    choice = "auto"
    try:
        if __package__:
            from backend.search_and_index.sql_database import get_setting
        else:
            from sql_database import get_setting
        choice = (get_setting("transcription_quality", "auto") or "auto").lower()
    except Exception:
        pass
    if choice == "best":
        return "whisper_best"
    if choice == "fast":
        return "whisper_fast"
    return "whisper_best" if has_gpu() else "whisper_fast"


def _setting(key, default):
    try:
        if __package__:
            from backend.search_and_index.sql_database import get_setting
        else:
            from sql_database import get_setting
        return get_setting(key, default) or default
    except Exception:
        return default


SEARCH_LANGUAGES = {"english": "semantic", "multilingual": "semantic_multi"}


def search_language():
    """english (the default) or multilingual: which text model search should use."""
    choice = str(_setting("search_language", "english")).lower()
    return choice if choice in SEARCH_LANGUAGES else "english"


def semantic_key():
    """The text model the student chose."""
    return SEARCH_LANGUAGES[search_language()]


def indexed_semantic_key():
    """The text model the library's vectors were made with. Search and indexing keep
    using it until the worker has re-encoded the library with the chosen one."""
    key = str(_setting("semantic_index_model", "semantic"))
    return key if key in ("semantic", "semantic_multi") else "semantic"


def needed_keys():
    return [semantic_key(), "visual", "summarizer", whisper_key()]


def is_ready(key):
    path = MODELS[key]["path"]
    if os.path.exists(os.path.join(path, MARKER)):
        return True
    # Folders saved by older TOBU versions have no marker, but no partial files either.
    return os.path.isdir(path) and os.listdir(path) and not os.path.isdir(os.path.join(path, ".cache"))


def _folder_bytes(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def status():
    """Per-model readiness and bytes on disk, plus the download's state."""
    models = {}
    for key in needed_keys():
        m = MODELS[key]
        ready = bool(is_ready(key))
        total = m["mb"] * 1024 * 1024
        done = total if ready else min(_folder_bytes(m["path"]), total)
        models[key] = {"label": m["label"], "ready": ready, "bytes": done, "total": total}
    return {
        "models": models,
        "ready": all(v["ready"] for v in models.values()),
        "downloading": _state["running"],
        "current": _state["current"],
        "error": _state["error"],
    }


def ensure_model(key):
    if is_ready(key):
        return
    from huggingface_hub import snapshot_download
    m = MODELS[key]
    print(f"Downloading {m['label']}: {m['repo']}")
    snapshot_download(m["repo"], local_dir=m["path"], allow_patterns=m["files"])
    shutil.rmtree(os.path.join(m["path"], ".cache"), ignore_errors=True)
    with open(os.path.join(m["path"], MARKER), "w") as f:
        f.write(m["repo"])


def ensure_all_models(keys=None):
    with _lock:
        if _state["running"]:
            return
        _state.update(running=True, error=None)
    try:
        for key in keys or needed_keys():
            _state["current"] = key
            ensure_model(key)
    except Exception as e:
        msg = str(e)
        if "connect" in msg.lower() or "resolve" in msg.lower() or "offline" in msg.lower():
            msg = "No internet connection. Connect once to download the models, then TOBU works offline."
        _state["error"] = msg
        print(f"[TOBU] Model download failed: {e}")
    finally:
        _state.update(running=False, current=None)


# Kept for older callers.
def ensure_semantic_model():
    ensure_model("semantic")


def ensure_visual_model():
    ensure_model("visual")


def ensure_summarizer_model():
    ensure_model("summarizer")


def ensure_whisper_model():
    ensure_model(whisper_key())


if __name__ == "__main__":
    ensure_all_models()
    print("Error: " + _state["error"] if _state["error"] else "All local models are ready.")
