"""Routes for getting lectures in (links, recordings, the sample course) and for
studying with them (transcripts, slide links, captions, timeline, image search)."""

import io
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from backend.search_and_index import api_service, sources, sql_database, study, slide_links
from backend.search_and_index.api_models import EnvelopeSuccess, HybridSearchRequest

router = APIRouter(prefix="/api/v1")


def _known(path):
    path = os.path.abspath(path)
    if not sql_database.is_known_path(path):
        raise HTTPException(status_code=404, detail="TOBU has not indexed this file.")
    return path


# ── Getting lectures in ──
class UrlIngestRequest(BaseModel):
    url: str
    folder_path: str


@router.post("/ingest/url", response_model=EnvelopeSuccess)
async def ingest_url(req: UrlIngestRequest):
    try:
        return {"ok": True, "data": sources.start_url_download(req.url, req.folder_path)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/ingest/downloads", response_model=EnvelopeSuccess)
async def list_downloads():
    return {"ok": True, "data": {"downloads": sources.downloads()}}


@router.post("/ingest/recording", response_model=EnvelopeSuccess)
async def ingest_recording(audio: UploadFile = File(...), folder_path: str = Form(...)):
    suffix = os.path.splitext(audio.filename or "")[1] or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(audio.file, tmp)
    try:
        return {"ok": True, "data": sources.save_recording(tmp.name, folder_path, audio.filename)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        os.remove(tmp.name)


@router.post("/sample/install", response_model=EnvelopeSuccess)
async def install_sample():
    return {"ok": True, "data": sources.install_sample()}


@router.get("/sample/status", response_model=EnvelopeSuccess)
async def sample_status():
    return {"ok": True, "data": sources.sample_status()}


# ── Studying a lecture ──
@router.get("/media/transcript", response_model=EnvelopeSuccess)
async def get_transcript(file_path: str):
    data = study.transcript(_known(file_path))
    if data is None:
        raise HTTPException(status_code=404, detail="This file has no transcript yet.")
    return {"ok": True, "data": data}


@router.get("/media/links", response_model=EnvelopeSuccess)
async def get_links(file_path: str):
    return {"ok": True, "data": slide_links.links_for(_known(file_path))}


@router.get("/media/captions")
async def get_captions(file_path: str, format: str = "srt"):
    if format not in ("srt", "vtt"):
        raise HTTPException(status_code=400, detail="format must be srt or vtt")
    text, name = study.captions(_known(file_path), format)
    if text is None:
        raise HTTPException(status_code=404, detail="Only lectures and recordings have captions.")
    media = "text/vtt" if format == "vtt" else "application/x-subrip"
    return PlainTextResponse(text, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/media/thumbnail")
async def get_thumbnail(path: str):
    from backend.search_and_index.visual_engine import THUMBNAIL_PATH
    resolved = Path(path).resolve()
    try:
        resolved.relative_to(Path(THUMBNAIL_PATH).resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Not a TOBU thumbnail")
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return FileResponse(resolved, media_type="image/jpeg")


# ── Searching ──
@router.post("/search/timeline", response_model=EnvelopeSuccess)
async def search_timeline(payload: HybridSearchRequest):
    payload.limit = max(payload.limit, 120)
    payload.semantic_limit = max(payload.semantic_limit, 120)
    payload.keyword_limit = max(payload.keyword_limit, 120)
    results = [r for r in api_service.search_hybrid(payload) if api_service.is_confident(r)]
    return {"ok": True, "data": {"query": payload.query, "files": study.timeline(results)}}


@router.post("/search/image", response_model=EnvelopeSuccess)
async def search_image(image: UploadFile = File(...)):
    from PIL import Image, UnidentifiedImageError
    from backend.search_and_index import visual_engine
    try:
        picture = Image.open(io.BytesIO(await image.read())).convert("RGB")
    except UnidentifiedImageError:
        raise HTTPException(status_code=400, detail="That file is not a picture TOBU can read.")
    items = []
    for r in visual_engine.search_frames(image=picture, limit=10):
        items.append({
            "file_path": r["file_path"], "file_name": os.path.basename(r["file_path"]),
            "start": r["timestamp"], "end": r["timestamp"] + 2.0, "text": "", "source_type": "video",
            "match_kind": "shown", "thumbnail": r.get("thumbnail_path"), "score": r["similarity"], "matched_by": ["image"],
        })
    for r in visual_engine.search_pages(picture, limit=5):
        items.append({
            "file_path": r["file_path"], "file_name": os.path.basename(r["file_path"]),
            "start": r["page"], "end": r["page"], "text": "", "source_type": "pdf",
            "match_kind": "page", "score": r["similarity"], "matched_by": ["image"],
        })
    items.sort(key=lambda r: -r["score"])
    return {"ok": True, "data": {"count": len(items), "items": items}}
