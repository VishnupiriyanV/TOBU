import os
import shutil
import subprocess
import sys
import uuid

if __package__:
    from backend.search_and_index import model_downloader
else:
    import model_downloader

MODULE_DIR = os.path.dirname(os.path.abspath(__file__))

if getattr(sys, 'frozen', False):
    PROJECT_ROOT = os.path.expanduser("~/.tobu")
    os.makedirs(PROJECT_ROOT, exist_ok=True)
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(MODULE_DIR, "..", ".."))

TEMP_DIR = os.path.join(PROJECT_ROOT, "data", "temp")
MODEL_WHISPER_PATH = model_downloader.MODEL_WHISPER_PATH

VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v")
AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac")


def ffmpeg_exe():
    """FFmpeg on PATH, else the copy bundled with imageio-ffmpeg, so students need not install it."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError("FFmpeg is missing, so TOBU cannot read audio. Reinstall TOBU to restore it.")


# ── Whisper ──
_WHISPER = {"model": None, "key": None, "device": None, "gpu_failed": False}


def _whisper_model_class():
    """faster-whisper imports PyAV when it loads, but only uses it to decode files, and
    TOBU passes it samples decoded by FFmpeg (_read_wav). The packaged app leaves PyAV
    out (it carries a second copy of FFmpeg's libraries), so a placeholder stands in
    while faster-whisper loads and is removed again, so other libraries still see that
    PyAV is not installed."""
    try:
        import av  # noqa: F401  (installed in development)
    except ImportError:
        import types
        sys.modules["av"] = types.ModuleType("av")
        try:
            from faster_whisper import WhisperModel
        finally:
            sys.modules.pop("av", None)
        return WhisperModel
    from faster_whisper import WhisperModel
    return WhisperModel


def _load(path, device):
    WhisperModel = _whisper_model_class()
    compute = "int8_float16" if device == "cuda" else "int8"
    return WhisperModel(path, device=device, compute_type=compute)


def get_whisper(force_cpu=False):
    if force_cpu:
        _WHISPER["gpu_failed"] = True
        model_downloader.mark_gpu_unavailable()  # auto mode then picks the fast model: turbo on a CPU is ~4x slower
    key = model_downloader.whisper_key()
    want = "cuda" if model_downloader.has_gpu() and not _WHISPER["gpu_failed"] else "cpu"
    if _WHISPER["model"] is not None and _WHISPER["key"] == key and _WHISPER["device"] == want:
        return _WHISPER["model"]
    if not model_downloader.is_ready(key):
        # The setting changed to a model not on disk yet: fetch it once, if online.
        try:
            model_downloader.ensure_model(key)
        except Exception:
            raise RuntimeError("The speech model is not downloaded yet. Connect to the internet once so TOBU can download it.")
    path = model_downloader.MODELS[key]["path"]
    try:
        model = _load(path, want)
    except Exception as e:
        if want != "cuda":
            raise
        print(f"[TOBU] GPU unavailable for Whisper ({e}); using the CPU")
        return get_whisper(force_cpu=True)  # picks the model again: fast, in auto mode
    _WHISPER.update(model=model, key=key, device=want)
    return model


def whisper_device():
    return _WHISPER["device"]


def extract_audio(input_path, output_path=None):
    """Converts to 16 kHz mono WAV. Returns None when the file has no sound track."""
    if output_path is None:
        output_path = os.path.join(TEMP_DIR, f"temp_{uuid.uuid4().hex}.wav")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    cmd = [ffmpeg_exe(), "-nostdin", "-y", "-i", input_path, "-vn", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", output_path]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace")
        print(f"Error extracting audio: {err[-800:]}")
        if "does not contain any stream" in err or "Output file #0 does not contain" in err or "matches no streams" in err:
            raise RuntimeError("This file has no sound track, so there is nothing to transcribe.")
        if "No such file" in err:
            raise RuntimeError("The file was moved or deleted before TOBU could read it.")
        if "Invalid data" in err or "moov atom not found" in err:
            raise RuntimeError("This file is damaged or still being written. TOBU will try again when it changes.")
        return None
    return output_path


def _read_wav(path):
    """The 16 kHz mono PCM WAV from extract_audio, as float32 samples.

    Passing samples (not a path) keeps faster-whisper from decoding with PyAV,
    whose API changes between versions broke transcription.
    """
    import wave
    import numpy as np
    with wave.open(path, "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise RuntimeError("Unexpected audio format from FFmpeg.")
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, np.int16).astype(np.float32) / 32768.0


def transcribe_audio(input_path, output_path=None, on_segments=None, every=60):
    """Transcribe a 16 kHz WAV.

    on_segments(segments_so_far, seconds_done): called about every `every` seconds of
    audio, so a lecture becomes searchable while it is still being transcribed.
    """
    model = get_whisper()
    fast = _WHISPER["key"] == "whisper_fast"
    # Not conditioning on the previous text stops Whisper's repetition loops, where one
    # line repeats for a minute and the real speech is lost. Course-term hotwords were
    # tried too: on MIT 6.0001 they did not lower the word error rate (4.4% vs 4.5%),
    # made segments 2-3x longer (worse timestamps) and triggered those loops.
    kwargs = {"beam_size": 1 if fast else 5, "vad_filter": True, "condition_on_previous_text": False}

    audio = _read_wav(input_path)

    def run(m):
        segments, info = m.transcribe(audio, **kwargs)
        transcript, last_report = [], 0.0
        for segment in segments:
            text = segment.text.strip()
            if text:
                transcript.append({"start": round(segment.start, 2), "end": round(segment.end, 2), "text": text})
            if on_segments and segment.end - last_report >= every:
                last_report = segment.end
                on_segments(list(transcript), segment.end, info.duration)
        return transcript, info

    try:
        transcript, info = run(model)
    except RuntimeError as e:
        # A missing CUDA library (cuBLAS, cuDNN) often fails here, at the first transcribe, not at load.
        if _WHISPER["device"] != "cuda" or not any(s in str(e).lower() for s in ("cuda", "cublas", "cudnn", "library")):
            raise
        print(f"[TOBU] GPU transcription failed ({e}); retrying on the CPU")
        model = get_whisper(force_cpu=True)
        kwargs["beam_size"] = 1 if _WHISPER["key"] == "whisper_fast" else 5
        transcript, info = run(model)

    return transcript, info.duration, info.language


def get_file_name(path):
    return os.path.basename(path)


def get_duration(path):
    """Duration in seconds, read by FFmpeg itself (bundled FFmpeg has no ffprobe)."""
    proc = subprocess.run([ffmpeg_exe(), "-nostdin", "-i", path], capture_output=True)
    err = proc.stderr.decode("utf-8", "replace")
    for line in err.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            stamp = line.split(",")[0].split("Duration:")[1].strip()
            if stamp == "N/A":
                return None
            h, m, s = stamp.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return None
