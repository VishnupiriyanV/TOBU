"""Reads text shown on screen in lecture frames: slides, code, board writing.

Uses RapidOCR (bundled ONNX models, works offline, nothing to install) when it is
available, else Tesseract if the system has it. Without either, OCR is skipped and
everything else still works.
"""

import shutil

_engine = {"loaded": False, "fn": None, "name": None}


def _load():
    if _engine["loaded"]:
        return _engine["fn"]
    _engine["loaded"] = True
    try:
        from rapidocr_onnxruntime import RapidOCR
        reader = RapidOCR()

        def rapid(rgb):
            result, _ = reader(rgb, use_cls=False)  # lecture text is upright; skipping the angle pass saves ~20%
            if not result:
                return ""
            # Each item: [box, text, confidence]; keep reading order (top to bottom, left to right)
            lines = sorted((r for r in result if r[2] >= 0.6), key=lambda r: (round(r[0][0][1] / 20), r[0][0][0]))
            return "\n".join(r[1] for r in lines)

        _engine.update(fn=rapid, name="rapidocr")
        return rapid
    except Exception:
        pass
    if shutil.which("tesseract"):
        try:
            import pytesseract
            from PIL import Image

            def tess(rgb):
                return pytesseract.image_to_string(Image.fromarray(rgb))

            _engine.update(fn=tess, name="tesseract")
            return tess
        except Exception:
            pass
    return None


def available():
    return _load() is not None


def engine_name():
    _load()
    return _engine["name"]


def read_text(rgb):
    """Text in an RGB numpy image, or "" when no OCR engine is available."""
    fn = _load()
    if fn is None:
        return ""
    try:
        return " ".join((fn(rgb) or "").split())
    except Exception as e:
        print(f"[TOBU] OCR failed on a frame: {e}")
        return ""
