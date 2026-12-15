<div align="center">

#  TOBU

### Search everything your lecturer said

*Lecture recordings, slides and notes in one offline library. Ask a question and jump to the exact moment in the video or the page in the slides.*

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square&logo=python)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com)
[![Electron](https://img.shields.io/badge/Electron-30-47848F?style=flat-square&logo=electron)](https://electronjs.org)
[![React](https://img.shields.io/badge/React-Vite-61DAFB?style=flat-square&logo=react)](https://vitejs.dev)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

</div>

![Searching a course for "gradient descent": a lecture at 12:31, a slide on page 7 and a note](docs/search.png)

---

## Why

Revising from recorded lectures is slow. You remember *that* the professor explained something, not *when*, so you scrub through 90-minute videos. Ctrl+F doesn't work on video, and keyword search misses explanations that use different words.

TOBU transcribes every lecture on your own machine, indexes the slides and notes next to it, and searches all of it by meaning. Results link straight to the timestamp or page.

## What it does

- **Ask in plain language.** "where was backprop explained?" finds the passage even if the lecturer said "propagating the error backwards".
- **Jump to the moment.** Video results play from the matched timestamp. Slide results open on the matched page.
- **Find what was shown, not only said.** TOBU reads the slides, code and board on screen, so a formula that was only written down is still found.
- **Slides linked to lectures.** While a lecture plays, TOBU shows which slide is on screen. Open a slide to see every moment it was discussed.
- **Across the course.** One query, one row per lecture: see every lecture a topic comes up in, in course order.
- **Transcript and chapters.** Read along with the current line highlighted, click any line to jump there, export captions (SRT).
- **Search by screenshot.** Paste or drop a screenshot of a slide to find when it was shown.
- **Add lectures any way.** A course folder (watched for new files), single files, a link (YouTube, Vimeo, public Panopto), or record from the microphone. Video, audio (`.mp3 .m4a .wav`…), PDF, Markdown and text.
- **Searchable while it indexes.** Each lecture becomes searchable in chunks as it is transcribed, with time left shown. Slides and notes go first.
- **Lectures in other languages.** Settings → Search language → Any language switches to a multilingual model (50+ languages). The library is re-encoded from its stored text; nothing is transcribed again.
- **Updates itself.** New versions download in the background and install when TOBU closes (Windows, Linux). On macOS, TOBU says when a new version is out.
- **Private.** Every model runs locally. Nothing leaves your computer, and it works offline once the models are downloaded.

![The Library: courses, files and live indexing progress](docs/library.png)

<sub>Screenshots use demo data.</sub>

## How it works

| Stage | Tech |
|---|---|
| Speech to text with timestamps | Faster-Whisper: `large-v3-turbo` with a GPU, `small` without |
| Slides and notes | PyMuPDF page extraction, paragraph chunking for Markdown/TXT |
| Semantic search | `all-MiniLM-L6-v2` embeddings in LanceDB |
| Keyword search | SQLite FTS5 |
| Ranking | Reciprocal Rank Fusion of meaning, exact words, screen text and frames |
| Video frames | CLIP `ViT-B-32` frame embeddings every 2 s; RapidOCR reads settled screens |
| Slide linking | CLIP picture match or OCR word overlap between frames and PDF pages |
| Job queue | SQLite-backed queue with retries, progress and crash recovery; watchdog file watcher |
| App | FastAPI backend, React + Vite UI, Electron shell, PyInstaller bundle |

---

## Accuracy

Measured on three real lectures (MIT 6.0001, Fall 2016, lectures 1–3, about 2 hours) with
30 questions written the way a student would ask them ("how does a while loop work",
"epsilon close enough answer"). The right answer for each comes from **MIT's human-made
captions**, not from TOBU's own transcript, so speech-recognition mistakes count against TOBU.
A hit counts when it is in the right lecture within 30 seconds of the answer.

| Search | Right moment first | In the top 5 |
|---|---|---|
| TOBU (meaning + exact words + screen) | **83%** | **97%** |
| Meaning only | 80% | 97% |
| Exact words only (like Ctrl+F) | 23% | 23% |

Exact-word search fails because students don't use the lecturer's words. These questions are
about what was said, so reading the screen did not change the score here; it matters for
formulas and code that are shown but not read aloud. Reproduce with `scripts/evaluate.py`
(the questions are in `scripts/eval_queries.json`).

**Other languages.** The same 30 questions asked in Spanish about these English lectures,
meaning-only search, scored by `scripts/compare_embeddings.py` (its simpler grouping of hits
gives slightly different numbers from the app):

| Text model | English questions: first / top 5 | Spanish questions: first / top 5 |
|---|---|---|
| all-MiniLM-L6-v2 (TOBU's default, 88 MB) | **83% / 97%** | 33% / 57% |
| paraphrase-multilingual-MiniLM-L12-v2 (470 MB) | 70% / 97% | **57% / 93%** |

The multilingual model costs English questions 13 points on the first result, so English
stays the default. Lectures recorded in another language have not been measured yet. The
speech model on a GPU (large-v3-turbo) transcribes 99 languages.

## Speed

A 43-minute lecture on a laptop (Intel i5-12450H, RTX 3050 6 GB):

| Step | With the GPU | CPU only |
|---|---|---|
| Speech to text | 2–4 min (`large-v3-turbo`) | about 5 min (`small`) |
| Reading the screen (frames + OCR) | 3–5 min | longer: CLIP runs on the CPU |
| Searchable | after the first 5 minutes of audio | same |

Word error rate against the human captions: 6.8% (`large-v3-turbo`) and 7.3% (`small`) on
lecture 1; 4.4% on lecture 2 (`large-v3-turbo`). If another program fills the GPU, TOBU
switches to the CPU and, in auto mode, to the faster model.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   Electron Shell (desktop/)                  │
│  main.js → spawns Python backend → loads React UI           │
└─────────────────┬───────────────────────────────────────────┘
                  │ http://127.0.0.1:8000
┌─────────────────▼───────────────────────────────────────────┐
│              FastAPI Backend (backend/search_and_index/)      │
│                                                               │
│  ┌─────────────┐  ┌──────────────┐  ┌───────────────────┐   │
│  │ aural_engine│  │visual_engine │  │  document_engine  │   │
│  │  (Whisper)  │  │   (CLIP)     │  │ (PyMuPDF/frontmatter)│ │
│  └──────┬──────┘  └──────┬───────┘  └─────────┬─────────┘   │
│         │                │                     │             │
│  ┌──────▼────────────────▼─────────────────────▼───────────┐ │
│  │            semantic_engine (MiniLM + LanceDB)           │ │
│  │          Hybrid RRF Search (semantic + keyword)         │ │
│  └────────────────────────┬────────────────────────────────┘ │
│                           │                                   │
│  ┌────────────────────────▼────────────────────────────────┐ │
│  │         sql_database.py  (SQLite — jobs + media)        │ │
│  └─────────────────────────────────────────────────────────┘ │
│                                                               │
│  ┌──────────────────────┐   ┌───────────────────────────────┐│
│  │  watchdog FileWatcher│   │  Background Worker Thread     ││
│  │  (auto-enqueue files)│   │  (job queue consumer)         ││
│  └──────────────────────┘   └───────────────────────────────┘│
└───────────────────────────────────────────────────────────────┘
┌─────────────────────────────────────────────────────────────┐
│             React Frontend (client/ — Vite + JSX)           │
│   Search · Library                                          │
└─────────────────────────────────────────────────────────────┘
```

### AI Models Used (all run locally)

| Model | Purpose | Source |
|---|---|---|
| `large-v3-turbo` (GPU) or `small` (CPU) | Speech-to-text transcription, multilingual | [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) |
| RapidOCR (PP-OCR, ONNX) | Reading slides, code and board text in frames | [RapidOCR](https://github.com/RapidAI/RapidOCR) |
| `clip-ViT-B-32` | Visual frame understanding & search | [CLIP via sentence-transformers](https://huggingface.co/sentence-transformers/clip-ViT-B-32) |
| `all-MiniLM-L6-v2` | Semantic text embeddings | [sentence-transformers](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) |
| `distilbart-cnn-6-6` | Automatic content summarization | [sshleifer/distilbart-cnn-6-6](https://huggingface.co/sshleifer/distilbart-cnn-6-6) |

---

## Requirements

### System

- **OS:** Windows 10/11 (64-bit) · macOS 12+ · Linux (Ubuntu 20.04+)
- **Python:** 3.10 or later
- **Node.js:** 18 or later
- **FFmpeg:** Bundled (imageio-ffmpeg). A system FFmpeg is used when present.
- **RAM:** 8 GB minimum (16 GB recommended)
- **GPU:** Optional. An NVIDIA GPU makes transcription about 4x faster (see [Speed](#speed))

### Supported File Types

| Type | Extensions |
|---|---|
| Video | `.mp4` `.mkv` `.avi` `.mov` `.webm` |
| Audio | `.mp3` `.m4a` `.wav` `.ogg` `.flac` `.aac` `.opus` |
| Documents | `.pdf` |
| Notes | `.md` `.txt` |

---

## Installation

### 1. Clone the Repository

```bash
git clone https://github.com/VishnupiriyanV/TOBU.git
cd TOBU
```

### 2. Set Up the Python Environment

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r backend/search_and_index/requirements.txt
```

> **NVIDIA GPU (optional):** TOBU downloads the CUDA libraries it needs (cuBLAS 12, cuDNN 9; about 1.3 GB) the first time it sees an NVIDIA card, on Windows and Linux. You can also `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` yourself. Without them, transcription runs on the CPU.

### 3. Install Node Dependencies

```bash
# Root (Electron shell)
npm install

# React frontend
cd client && npm install && cd ..
```

### 4. Download AI Models

On first launch, TOBU's onboarding wizard handles model downloads automatically.  
To pre-download manually:

```bash
python backend/search_and_index/model_downloader.py
```

This downloads the models this computer needs into `models/`: about 1.6 GB without a GPU, 2.7 GB with one.

---

## Running in Development

```bash
# Terminal 1 — Start the FastAPI backend
python -m uvicorn backend.search_and_index.api_app:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Start the full Electron + React app
npm start
```

The Electron window will open automatically once the React dev server is ready on `http://localhost:5173`.

---

## Building for Distribution

```bash
npm run dist
```

This builds the interface (`client/dist/`), bundles the engine with PyInstaller (`scripts/build_backend.py` → `dist/fastapi-server/`), and packages both with electron-builder into `release/`: an NSIS installer on Windows, a DMG on macOS, an AppImage on Linux. Models are not bundled; the app downloads them on first run.

Pushing a version tag (`git tag v1.2.0 && git push --tags`) runs `.github/workflows/release.yml`, which builds all three on GitHub Actions, checks that each built engine starts, indexes a note and finds it (`scripts/smoke_engine.py`), and attaches the installers and their update files (`latest*.yml`) to a release. Installed copies update from that release. Bump `version` in `package.json` before tagging. The builds are unsigned: Windows SmartScreen and macOS Gatekeeper will warn until signing certificates are added.

---

## Testing

### Backend tests (no models needed)

```bash
python -m pytest tests
```

### Interface walkthrough (no models needed)

Runs the interface in Chrome against a fake backend and checks 113 behaviours. Both suites run on every push
(`.github/workflows/test.yml`).

```bash
cd tests/ui && npm install
npm --prefix ../../client run dev &   # interface on :5173
node walkthrough.mjs                   # port 8000 must be free
```

### Search accuracy

See [Accuracy](#accuracy). Download the three lectures, their slides and MIT's captions
(about 300 MB, into `data/eval`), add `data/eval/MIT 6.0001` as a course and let it index, then:

```bash
python scripts/fetch_eval_course.py
python scripts/evaluate.py --captions data/eval --course "data/eval/MIT 6.0001"
```

### Smoke Test the API

```bash
# With the backend running on port 8000
python test_api_smoke.py
```

### Check Backend Health

```bash
curl http://127.0.0.1:8000/api/v1/health
```

### Manually Index a File

```bash
# Drop a file into the watch folder; it will be auto-detected and queued
cp my_video.mp4 watch/

# Or POST directly to the ingest API
curl -X POST http://127.0.0.1:8000/api/v1/ingest/file \
  -H "Content-Type: application/json" \
  -d '{"file_path": "/absolute/path/to/my_video.mp4"}'
```

### Query the Search API

```bash
curl -X POST http://127.0.0.1:8000/api/v1/search/hybrid \
  -H "Content-Type: application/json" \
  -d '{"query": "gradient descent", "limit": 5}'
```

---

## How TOBU Processes a File

Below is the full indexing pipeline for a video file:

```
File dropped into watch/ folder
        │
        ▼
FileWatcher (watchdog) detects change
  → debounce 2s → stability check (size + mtime unchanged)
        │
        ▼
Job enqueued in SQLite (status: queued)
        │
        ▼
Background Worker picks up job
  1. [5%]   Hash check — skip if file unchanged
  2. [15%]  Extract audio → 16kHz mono WAV (ffmpeg)
  3. [22%]  Read duration (ffmpeg probe)
  4. [45%]  Transcribe audio (Whisper distil-large-v3, VAD filtered)
  5. [50%]  Delete temp WAV
  6. [65%]  Summarize transcript (DistilBART, chunked 1024 tokens)
  7. [75%]  Save to SQLite (media record + transcript segments)
  8. [85%]  Save semantic embeddings to LanceDB (MiniLM, sentence-window chunking)
  9. [90%]  Save summary embedding to LanceDB
 10. [97%]  Index visual frames (CLIP, 1 frame / 2 sec, batch 50, thumbnails saved)
 11. [100%] Job marked done
```

For PDFs and notes, steps 2–5 are replaced with page/paragraph extraction respectively.

---

## Search: How Hybrid RRF Works

Every query runs **two retrieval strategies in parallel**, then merges them:

1. **Semantic Search** — embeds your query with MiniLM and finds nearest neighbors in LanceDB (top 40)
2. **Keyword Search** — full-text FTS5 search in SQLite (top 40)

Results are fused using **Reciprocal Rank Fusion (RRF)**:

```
score(doc) = Σ  1 / (k + rank_in_source)   where k = 60
```

The final ranked list can be filtered by:
- **Source type** (`video`, `pdf`, `note`)
- **Folder prefix** (workspace scoping)
- **Date range** (`added_at` from SQLite)
- **Minimum score** threshold

---

## Edge Cases & Robustness

| Scenario | How TOBU Handles It |
|---|---|
| File still being copied when detected | Stability check: waits for size + mtime to stop changing |
| Temp/partial files (`.tmp`, `.part`, `.crdownload`) | Filtered by suffix and name pattern before enqueueing |
| File deleted from vault | Records removed from SQLite + LanceDB + thumbnails cleaned up |
| Job crash mid-processing | Retry counter incremented; re-queued up to `max_retries`, then marked `failed` |
| Stale `running` jobs on startup | `reset_stale_running_jobs()` re-queues them at boot |
| CUDA unavailable at runtime | Automatically falls back to CPU for Whisper and CLIP |
| Model files missing | Raises `RuntimeError` with a message pointing to the onboarding flow |
| Video with no valid audio track | `extract_audio` returns `None`; job raises `RuntimeError` and is retried |
| Video with invalid / zero FPS | Logged and skipped in `visual_engine` |
| Same file re-added unchanged | SHA-256 hash check detects no change; job marked `skipped_unchanged` |
| Duplicate job for same path | `enqueue_job` is idempotent; returns existing job ID |
| Empty transcript / document | Guarded with early return — "No valid segments" logged |

---

## API Reference

The backend exposes a versioned REST API at `http://127.0.0.1:8000/api/v1/`.

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/search/hybrid` | Hybrid search. Body: `query`, `limit`, `source_types` (`video`/`audio`/`pdf`/`note`), `folders`, `date_from`, `date_to`, `min_score`, `signals` (any of `semantic`, `keyword`, `screen`, `frame`) |
| `POST` | `/search/timeline` | Same body; confident hits grouped by file, in course order |
| `POST` | `/search/image` | Multipart `image`: lecture moments and slide pages that look like it |
| `POST` | `/search/semantic?query=` | Semantic-only search |
| `POST` | `/search/keyword?query=` | FTS5 keyword-only search |
| `GET` | `/library` | Every indexed or queued file with its state, grouped by folder |
| `POST` | `/ingest/file` | Queue one file (`file_path`; type inferred from extension) |
| `POST` | `/ingest/folder` | Queue every supported file in a folder (`folder_path`, `recursive`) |
| `POST` | `/ingest/reindex` | Drop a file's index and queue it again |
| `DELETE` | `/ingest/file?file_path=` | Remove a file from the index (disk untouched) |
| `DELETE` | `/system/workspace-folder` | Remove a whole folder from the index (disk untouched) |
| `GET` | `/jobs/` | Indexing jobs with status and progress |
| `POST` | `/jobs/{id}/retry` · `/jobs/{id}/cancel` | Retry a failed job, cancel a queued one |
| `GET` | `/media/serve?file_path=` | Stream an indexed file to the player |
| `GET` | `/media/{id}` · `/media/{id}/segments` | File metadata and transcript segments |
| `GET` | `/media/transcript?file_path=` | Transcript with chapters |
| `GET` | `/media/links?file_path=` | Slide pages shown in a lecture, or lecture moments for each page of a PDF |
| `GET` | `/media/captions?file_path=&format=srt\|vtt` | Captions file |
| `POST` | `/ingest/url` · `GET /ingest/downloads` | Download a lecture from a link (`url`, `folder_path`) and its progress |
| `POST` | `/ingest/recording` | Multipart `audio` + `folder_path`: save a microphone recording and index it |
| `POST` | `/sample/install` · `GET /sample/status` | Download and index the sample course |
| `GET` | `/health` · `/system/status` | Health and queue stats |
| `GET` | `/system/models/status` · `POST /system/models/download` | Model download state, bytes per model |
| `GET` · `POST` | `/system/settings` | `transcription_quality`: `auto`, `fast` or `best` |

All responses follow a consistent envelope:
```json
{ "ok": true,  "data": { ... } }
{ "ok": false, "error": { "code": "...", "message": "..." } }
```

---

## Project Structure

```
TOBU/
├── backend/
│   └── search_and_index/
│       ├── api_app.py            # FastAPI app + lifespan (worker + watcher startup)
│       ├── api_routes_*.py       # Route handlers (search, jobs, ingest, media, system)
│       ├── aural_engine.py       # Whisper transcription + ffmpeg audio extraction
│       ├── visual_engine.py      # CLIP frames, slide-page embeddings, settled-screen OCR
│       ├── ocr.py                # RapidOCR (Tesseract fallback)
│       ├── slide_links.py        # Which slide page was on screen when
│       ├── study.py              # Transcript, chapters, captions, course timeline
│       ├── sources.py            # Download from a link, recordings, sample course
│       ├── vocabulary.py         # Key terms (chapter titles)
│       ├── semantic_engine.py    # MiniLM embeddings + LanceDB vector store
│       ├── document_engine.py    # PDF (PyMuPDF) + Markdown/TXT processing
│       ├── summarizer.py         # DistilBART summarization
│       ├── runtime_service.py    # Worker loop + hybrid RRF search
│       ├── sql_database.py       # SQLite schema, job queue, FTS5 search
│       ├── watch.py              # Watchdog filesystem observer + debouncer
│       ├── model_downloader.py   # Model download + path management
│       └── requirements.txt
├── client/                       # React + Vite frontend
│   └── src/
│       ├── pages/                # Search, Library
│       └── components/
├── desktop/                      # Electron shell
│   ├── main.js                   # Spawns backend, loads UI
│   └── preload.js
├── models/                       # Local AI model weights (git-ignored)
├── data/                         # SQLite DB, LanceDB vectors, thumbnails
├── watch/                        # Default vault drop folder
├── scripts/
│   ├── build_backend.py          # PyInstaller build script
│   ├── fetch_eval_course.py      # Downloads the evaluation lectures and captions
│   ├── evaluate.py               # Search accuracy against human captions
│   └── compare_embeddings.py     # Text-embedding models compared, English and Spanish
├── tests/                        # pytest backend tests; ui/ browser walkthrough
├── build-resources/              # App icons
├── .github/workflows/            # test.yml on every push; release.yml builds installers
└── tobu-server.spec              # PyInstaller spec file
```

---

## Roadmap

### Done
- [x] In-app playback with a follow-along transcript and chapters
- [x] Search by screenshot; reading slides, code and board text off the screen
- [x] Slides linked to the lecture moments they were shown
- [x] Audio files and microphone recordings; lectures from a link
- [x] Course folders added, watched and removed from the UI
- [x] Captions export (SRT, VTT)
- [x] Installer config and release workflow for Windows, macOS and Linux (the workflow has not run on GitHub yet; builds are unsigned)

### Next
- [ ] Code signing for Windows and macOS
- [ ] Scanned PDFs (OCR of page images)
- [ ] Speaker labels (lecturer vs. student questions)
- [ ] Export search results and transcripts to Markdown

TOBU deliberately does not generate answers with a language model: it shows where your
lecturer said it, so nothing it returns can be made up.

---

## Credits & Acknowledgements

TOBU is built on the shoulders of outstanding open-source projects:

| Project | Role |
|---|---|
| [**Faster-Whisper**](https://github.com/SYSTRAN/faster-whisper) by SYSTRAN | Efficient CTranslate2-based Whisper inference |
| [**sentence-transformers**](https://github.com/UKPLab/sentence-transformers) by UKPLab | MiniLM semantic embeddings + CLIP visual embeddings |
| [**LanceDB**](https://github.com/lancedb/lancedb) | Embedded vector database for semantic search |
| [**FastAPI**](https://github.com/tiangolo/fastapi) by Sebastián Ramírez | High-performance async API framework |
| ["Red panda face"](https://commons.wikimedia.org/wiki/File:Red_panda.svg) by revzack (Openclipart) | The mascot and app icon; public domain (CC0 1.0) |
| [**Uvicorn**](https://github.com/encode/uvicorn) | ASGI server |
| [**ffmpeg-python**](https://github.com/kkroening/ffmpeg-python) | Python bindings for FFmpeg |
| [**PyMuPDF (fitz)**](https://github.com/pymupdf/PyMuPDF) | PDF text extraction |
| [**OpenCV**](https://opencv.org/) | Video frame extraction |
| [**Watchdog**](https://github.com/gorakhargosh/watchdog) | Filesystem event monitoring |
| [**Hugging Face Transformers**](https://github.com/huggingface/transformers) | DistilBART summarization |
| [**Electron**](https://electronjs.org/) | Cross-platform desktop shell |
| [**Vite**](https://vitejs.dev/) + [**React**](https://react.dev/) | Frontend tooling and UI framework |
| [**PyInstaller**](https://pyinstaller.org/) | Python app bundling |
| [**python-frontmatter**](https://github.com/eyeseast/python-frontmatter) | YAML front-matter parsing for Markdown |



---

## License

MIT License — see [LICENSE](LICENSE) for details.

---
## Authors


- [Vishnupiriyan V](https://github.com/VishnupiriyanV)
- [S Kavinikitha](https://github.com/s-kavinikitha)
- [Vishal M](https://github.com/Valiant-Vishal)
- [Nishanth S](https://github.com/NishanthGit3)

<div align="center">
<sub>Built for the ❤️ love of the game.</sub>
</div>
