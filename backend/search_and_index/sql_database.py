import re
import sqlite3
import json
import os
import hashlib
import time
import shutil
from datetime import datetime
import lancedb


MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
import sys
if getattr(sys, 'frozen', False):
    # When packaged via PyInstaller, route all data to ~/.tobu
    PROJECT_ROOT = os.path.expanduser("~/.tobu")
    os.makedirs(PROJECT_ROOT, exist_ok=True)
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(MODULE_DIR, "..", ".."))
DB_DIR = os.path.join(PROJECT_ROOT, "data", "database")
DATABASE_PATH = os.path.join(DB_DIR, "brain.db")
os.makedirs(DB_DIR, exist_ok=True)
VECTOR_DB_PATH = os.path.join(DB_DIR, "vector_data")
THUMBNAIL_PATH = os.path.join(PROJECT_ROOT, "data", "thumbnails")
RECENT_DUPLICATE_SECONDS = 12
VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v")
AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac")
VECTOR_TABLES = ("semantic_segments", "summary_segments", "visual_moments", "visual_frames", "slide_pages")
SUPPORTED_EXTS = set(VIDEO_EXTS + AUDIO_EXTS + (".pdf", ".md", ".txt"))
#create table

def initialize_db():
    with sqlite3.connect(DATABASE_PATH) as connection:
        mediaFiles_create_table = """

        CREATE TABLE IF NOT EXISTS media_files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT UNIQUE NOT NULL,
        file_name TEXT NOT NULL,
        source_type TEXT DEFAULT 'video',  --'video','pdf','markdown','txt'
        duration_seconds REAL, -- NULL for non media
        summary TEXT,
        added_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        status TEXT DEFAULT 'pending', --pending,processing,indexed,error
        file_hash TEXT


        )

        """


        transcript_fts ="""

        CREATE VIRTUAL TABLE IF NOT EXISTS transcripts_fts USING fts5(
            media_id UNINDEXED ,
            location_start UNINDEXED,
            location_end UNINDEXED,
            content,
            file_name
            );
        """

        jobs_create_table = """
        CREATE TABLE IF NOT EXISTS indexing_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_path TEXT NOT NULL,
            source_type TEXT,
            status TEXT NOT NULL DEFAULT 'queued', -- queued,running,failed,done,cancelled
            stage TEXT NOT NULL DEFAULT 'pending',
            progress REAL NOT NULL DEFAULT 0,
            retries INTEGER NOT NULL DEFAULT 0,
            max_retries INTEGER NOT NULL DEFAULT 3,
            error_message TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        """

        jobs_status_index = """
        CREATE INDEX IF NOT EXISTS idx_indexing_jobs_status_created
        ON indexing_jobs(status, created_at);
        """


        settings_create_table = """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """

        cursor = connection.cursor()

        try:
            cursor.execute(mediaFiles_create_table)
            cursor.execute(transcript_fts)
            cursor.execute(jobs_create_table)
            cursor.execute(jobs_status_index)
            cursor.execute(settings_create_table)
            
            _add_column(cursor, "indexing_jobs", "eta_seconds", "REAL")
            _add_column(cursor, "media_files", "language", "TEXT")
            _add_column(cursor, "media_files", "origin_url", "TEXT")
            _add_column(cursor, "media_files", "chapters", "TEXT")
            ensure_screen_table(connection)

            # Initial onboarding status
            cursor.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES ('onboarding_completed', 'false')")
            
            connection.commit()
        except Exception as e:
            print(f"Database init error: {e}")
            connection.rollback()

def _add_column(cursor, table, column, kind):
    cols = {r[1] for r in cursor.execute(f"PRAGMA table_info({table})")}
    if column not in cols:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")

def get_media_id(file_path):
    """Get media_id for an existing file path."""
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT id FROM media_files WHERE file_path = ?", (file_path,))
        result = cursor.fetchone()
        return result[0] if result else None


#FOR SAVING TRANSCRIPT
def save_to_db(file_path, file_name, duration, transcript_data,source_type="video", summary=None, current_hash=None,
               partial=False, language=None, origin_url=None):
    """Save a file's text. partial=True saves what is transcribed so far: searchable at once,
    but with no hash, so a file interrupted mid-way is indexed again rather than skipped."""
    connection = sqlite3.connect(DATABASE_PATH)
    cursor = connection.cursor()

    

    try:
        cursor.execute("SELECT id FROM media_files WHERE file_path = ?", (file_path,))
        existing_row = cursor.fetchone()
        if partial:
            current_hash = None
        elif current_hash is None:
            current_hash = compute_file_hash(file_path)
        state = 'indexing' if partial else 'indexed'

        if existing_row is not None:
            media_id = existing_row[0]
            cursor.execute(
                """
                UPDATE media_files
                SET file_name = ?,
                    duration_seconds = ?,
                    source_type = ?,
                    summary = COALESCE(?, summary),
                    status = ?,
                    file_hash = ?,
                    language = COALESCE(?, language),
                    origin_url = COALESCE(?, origin_url)
                WHERE id = ?
                """,
                (file_name, duration, source_type, summary, state, current_hash, language, origin_url, media_id),
            )
            cursor.execute("DELETE FROM transcripts_fts WHERE media_id = ?", (media_id,))
        else:
            insert_cmd = """INSERT INTO media_files (file_path,file_name,duration_seconds,source_type,status,summary,file_hash,language,origin_url) VALUES (?,?,?,?,?,?,?,?,?)"""
            cursor.execute(insert_cmd, (file_path, file_name, duration,source_type, state, summary,current_hash, language, origin_url))
            media_id = cursor.lastrowid

        data_to_insert = (
            (
                media_id,
                seg['start'] if seg.get('start') is not None else seg.get('page'),
                seg['end'] if seg.get('end') is not None else seg.get('page'),
                seg['text'],
                file_name,
            )
            for seg in transcript_data
        )

        cursor.executemany("""
            INSERT INTO transcripts_fts (media_id, location_start, location_end, content, file_name)
            VALUES (?, ?, ?, ?, ?)
        """, data_to_insert)

        connection.commit()
        print(f"indexed: {file_name}")

        return media_id

    except Exception as e:
        print(f"Database Error:{e}")
        connection.rollback()
        return None

    finally:
        connection.close()


#for final json

def fts_query(query):
    """An FTS5 query that ranks the exact phrase first, then passages with every word."""
    words = re.findall(r"\w+", query.lower())
    if not words:
        return None
    phrase = '"' + " ".join(words) + '"'
    if len(words) == 1:
        return phrase + "*" if len(words[0]) >= 4 else phrase
    return f"{phrase} OR ({' AND '.join(chr(34) + w + chr(34) for w in words)})"


def search_to_json(query, limit=50):
    match = fts_query(query)
    if not match:
        return []
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT f.file_name, f.file_path, t.location_start, t.location_end,
                   t.content AS text, bm25(transcripts_fts) AS score
            FROM transcripts_fts t
            JOIN media_files f ON t.media_id = f.id
            WHERE transcripts_fts MATCH ?
            ORDER BY score
            LIMIT ?
            """,
            (match, limit),
        ).fetchall()
    return [{
        "file_name": r["file_name"],
        "file_path": os.path.abspath(r["file_path"]),
        "start": r["location_start"],
        "end": r["location_end"],
        "text": r["text"],
        "score": r["score"],
    } for r in rows]


def ensure_screen_table(connection):
    connection.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS screen_text USING fts5(media_id UNINDEXED, t_start UNINDEXED, t_end UNINDEXED, content)"
    )


def save_screen_text(media_id, screens):
    """Text read off the screen (slides, code, board) for a video, by time."""
    with sqlite3.connect(DATABASE_PATH) as connection:
        ensure_screen_table(connection)
        connection.execute("DELETE FROM screen_text WHERE media_id = ?", (media_id,))
        connection.executemany(
            "INSERT INTO screen_text (media_id, t_start, t_end, content) VALUES (?, ?, ?, ?)",
            [(media_id, s["start"], s["end"], s["text"]) for s in screens],
        )
        connection.commit()


def search_screen_text(query, limit=20):
    match = fts_query(query)
    if not match:
        return []
    with sqlite3.connect(DATABASE_PATH) as connection:
        ensure_screen_table(connection)
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT f.file_name, f.file_path, s.t_start, s.t_end, s.content, bm25(screen_text) AS score
            FROM screen_text s JOIN media_files f ON f.id = s.media_id
            WHERE screen_text MATCH ?
            ORDER BY score LIMIT ?
            """,
            (match, limit),
        ).fetchall()
    return [{
        "file_name": r["file_name"], "file_path": os.path.abspath(r["file_path"]),
        "start": r["t_start"], "end": r["t_end"], "text": r["content"], "score": r["score"],
    } for r in rows]


def _forget_links(cursor, paths):
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS slide_links (pdf_path TEXT NOT NULL, page INTEGER NOT NULL, video_path TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, score REAL NOT NULL)"
    )
    for p in paths:
        cursor.execute("DELETE FROM slide_links WHERE pdf_path = ? OR video_path = ?", (p, p))


def compute_file_hash(path,chunk_size=1024 * 1024):
    h = hashlib.sha256()
    with open(path,"rb") as f:
        chunk = f.read(chunk_size)
        while chunk:
            h.update(chunk)
            chunk = f.read(chunk_size)
    return h.hexdigest()


#return true if the file should be processed (not yet indexed, or hash has changed)
def should_process(file_path):
    if not os.path.exists(file_path):
        return False, None
        
    current_hash = compute_file_hash(file_path)
    with sqlite3.connect(DATABASE_PATH) as connection:
        row = connection.execute(
            "SELECT file_hash FROM media_files WHERE file_path = ?", (file_path,)
        ).fetchone()

    if row is None:
        return True, current_hash
    return row[0] != current_hash, current_hash

def forget_file_hash(file_path):
    """After a failed run: the next attempt must index the file again, not skip it as unchanged."""
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute("UPDATE media_files SET file_hash = NULL WHERE file_path = ?", (file_path,))


def delete_file_records(file_path):
    """Remove a file's records from media_files and transcripts_fts."""
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        _forget_jobs(cursor, file_path)
        connection.commit()
        cursor.execute("SELECT id FROM media_files WHERE file_path = ?", (file_path,))
        row = cursor.fetchone()
        if row is None:
            return
        media_id = row[0]

        
        try:
            db = lancedb.connect(VECTOR_DB_PATH)
            for table_name in VECTOR_TABLES:
                if table_name in db.table_names():
                    table = db.open_table(table_name)
                    table.delete(f"media_id = {int(media_id)}")
        except Exception as e:
            print(f"Vector cleanup error for {file_path}: {e}")

        
        if os.path.isdir(THUMBNAIL_PATH):
            prefix = f"{media_id}_"
            for name in os.listdir(THUMBNAIL_PATH):
                if name.startswith(prefix):
                    thumb_path = os.path.join(THUMBNAIL_PATH, name)
                    try:
                        os.remove(thumb_path)
                    except Exception:
                        pass

        cursor.execute("DELETE FROM transcripts_fts WHERE media_id = ?", (media_id,))
        ensure_screen_table(connection)
        cursor.execute("DELETE FROM screen_text WHERE media_id = ?", (media_id,))
        _forget_links(cursor, [file_path])
        cursor.execute("DELETE FROM media_files WHERE id = ?", (media_id,))
        connection.commit()
        print(f"Removed from index: {file_path}")

def remove_workspace_folder(folder_path):
    """Safely remove app data for all files prefixed with the folder path."""
    normalized = os.path.abspath(folder_path)
    prefix = normalized + os.sep
    
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        _forget_jobs(cursor, normalized, folder=True)
        connection.commit()
        cursor.execute("SELECT id, file_path FROM media_files WHERE file_path = ? OR file_path LIKE ?", (normalized, prefix + '%'))
        rows = cursor.fetchall()
        
        if not rows:
            return {"embeddings": 0, "transcripts": 0, "index_entries": 0}
            
        media_ids = [r[0] for r in rows]
        media_ids_str = ",".join(map(str, media_ids))
        
        cursor.execute(f"SELECT COUNT(*) FROM transcripts_fts WHERE media_id IN ({media_ids_str})")
        transcripts_count = cursor.fetchone()[0]
        
        index_entries_count = len(media_ids)
        embeddings_count = 0
        
        try:
            db = lancedb.connect(VECTOR_DB_PATH)
            for table_name in VECTOR_TABLES:
                if table_name in db.table_names():
                    table = db.open_table(table_name)
                    # For metrics, we can query it first using an index/map or estimate. In LanceDB, count is not always O(1).
                    try:
                       res = table.search().where(f"media_id IN ({media_ids_str})")
                       if hasattr(res, 'to_arrow'):
                         embeddings_count += len(res.to_arrow())
                    except Exception:
                       pass # Fallback if search fails
                    table.delete(f"media_id IN ({media_ids_str})")
        except Exception as e:
            print(f"Vector cleanup error for {folder_path}: {e}")
            
        if os.path.isdir(THUMBNAIL_PATH):
            for m_id in media_ids:
                prefix_thumb = f"{m_id}_"
                for name in os.listdir(THUMBNAIL_PATH):
                    if name.startswith(prefix_thumb):
                        try:
                            os.remove(os.path.join(THUMBNAIL_PATH, name))
                        except Exception:
                            pass
                            
        cursor.execute(f"DELETE FROM transcripts_fts WHERE media_id IN ({media_ids_str})")
        ensure_screen_table(connection)
        cursor.execute(f"DELETE FROM screen_text WHERE media_id IN ({media_ids_str})")
        _forget_links(cursor, [r[1] for r in rows])
        cursor.execute(f"DELETE FROM media_files WHERE id IN ({media_ids_str})")
        
        connection.commit()
        
        return {
            "embeddings": embeddings_count,
            "transcripts": transcripts_count,
            "index_entries": index_entries_count
        }

def save_doc_to_db(file_path, file_name, segments, source_type="note", summary=None, current_hash=None):
    return save_to_db(
        file_path,
        file_name,
        None,
        segments,
        source_type=source_type,
        summary=summary,
        current_hash=current_hash,
    )

def enqueue_job(file_path, source_type=None, max_retries=3):
    normalized_path = os.path.abspath(file_path)
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()

        
        cursor.execute(
            """
            SELECT id FROM indexing_jobs
            WHERE file_path = ? AND status IN ('queued', 'running')
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (normalized_path,),
        )
        exists = cursor.fetchone()
        if exists:
            return exists[0], False

        # for noisy repeated file-system events
        cursor.execute(
            """
            SELECT id FROM indexing_jobs
            WHERE file_path = ?
              AND created_at >= datetime('now', ?)
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (normalized_path, f"-{int(RECENT_DUPLICATE_SECONDS)} seconds"),
        )
        recent = cursor.fetchone()
        if recent:
            return recent[0], False

        # Pre-check: If already indexed and hash hasn't changed, don't even enqueue.
        # This prevents the job queue from filling up with "SKIPPED_UNCHANGED" entries.
        if os.path.exists(normalized_path):
            try:
                current_hash = compute_file_hash(normalized_path)
                cursor.execute(
                    "SELECT file_hash FROM media_files WHERE file_path = ?", (normalized_path,)
                )
                row = cursor.fetchone()
                if row and row[0] == current_hash:
                    # File is already indexed and unchanged. 
                    return -1, False
            except Exception:
                pass # Fallback to enqueuing if hash calculation fails

        cursor.execute(
            """
            INSERT INTO indexing_jobs (file_path, source_type, status, stage, progress, max_retries)
            VALUES (?, ?, 'queued', 'pending', 0, ?)
            """,
            (normalized_path, source_type, max_retries),
        )
        connection.commit()
        return cursor.lastrowid, True

def fetch_next_job():
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()

       
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute(
            """
            SELECT id, file_path, source_type, retries, max_retries
            FROM indexing_jobs
            WHERE status = 'queued'
            ORDER BY CASE WHEN source_type IN ('pdf', 'note') THEN 0 ELSE 1 END, id ASC
            LIMIT 1
            """
        )
        row = cursor.fetchone()
        if row is None:
            connection.commit()
            return None

        cursor.execute(
            """
            UPDATE indexing_jobs
            SET status = 'running',
                stage = 'starting',
                progress = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status = 'queued'
            """,
            (row["id"],),
        )

        if cursor.rowcount != 1:
            connection.commit()
            return None

        connection.commit()
        return dict(row)
    
def update_job_status(job_id, status, stage=None, progress=None, error_message=None, eta_seconds=None):
    fields = ["status = ?", "updated_at = CURRENT_TIMESTAMP", "eta_seconds = ?"]
    params = [status, eta_seconds]

    if stage is not None:
        fields.append("stage = ?")
        params.append(stage)
    if progress is not None:
        fields.append("progress = ?")
        params.append(progress)
    if error_message is not None:
        fields.append("error_message = ?")
        params.append(error_message)
    elif status == "done":  # an earlier attempt's error no longer applies
        fields.append("error_message = NULL")

    params.append(job_id)

    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            f"UPDATE indexing_jobs SET {', '.join(fields)} WHERE id = ?",
            tuple(params),
        )
        connection.commit()

def increment_retry(job_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE indexing_jobs
            SET retries = retries + 1,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (job_id,),
        )
        connection.commit()

def get_job_retries(job_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT retries, max_retries FROM indexing_jobs WHERE id = ?",
            (job_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return 0, 0
        return row[0], row[1]


def requeue_job(job_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE indexing_jobs
            SET status = 'queued',
                stage = 'pending',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (job_id,),
        )
        connection.commit()

def reset_stale_running_jobs():
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE indexing_jobs
            SET status = 'queued',
                stage = 'pending',
                updated_at = CURRENT_TIMESTAMP
            WHERE status = 'running'
            """
        )
        connection.commit()

def cancel_jobs_for_path(file_path):
    normalized_path = os.path.abspath(file_path)
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE indexing_jobs
            SET status = 'cancelled',
                stage = 'cancelled',
                updated_at = CURRENT_TIMESTAMP
            WHERE file_path = ? AND status IN ('queued', 'running')
            """,
            (normalized_path,),
        )
        connection.commit()

def get_job(job_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT id, file_path, source_type, status, stage, progress, retries,
                   max_retries, error_message, created_at, updated_at
            FROM indexing_jobs
            WHERE id = ?
            """,
            (job_id,),
        ).fetchone()
        return dict(row) if row else None


def list_jobs(status=None, limit=100):
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        if status:
            rows = connection.execute(
                """
                SELECT id, file_path, source_type, status, stage, progress, retries,
                       max_retries, error_message, created_at, updated_at
                FROM indexing_jobs
                WHERE status = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT id, file_path, source_type, status, stage, progress, retries,
                       max_retries, error_message, created_at, updated_at
                FROM indexing_jobs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


def retry_job(job_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE indexing_jobs
            SET status = 'queued',
                stage = 'pending',
                progress = 0,
                error_message = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status IN ('failed', 'cancelled')
            """,
            (job_id,),
        )
        connection.commit()
        return cursor.rowcount == 1


def cancel_job(job_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE indexing_jobs
            SET status = 'cancelled',
                stage = 'cancelled',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status IN ('queued', 'running')
            """,
            (job_id,),
        )
        connection.commit()
        return cursor.rowcount == 1


def get_media_detail(media_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT id, file_path, file_name, source_type, duration_seconds,
                   summary, added_at, status, file_hash
            FROM media_files
            WHERE id = ?
            """,
            (media_id,),
        ).fetchone()
        return dict(row) if row else None


def get_media_segments(media_id, limit=200):
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT location_start AS start,
                   location_end AS end,
                   content AS text,
                   file_name
            FROM transcripts_fts
            WHERE media_id = ?
            LIMIT ?
            """,
            (media_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_db_stats():
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        media_count = cursor.execute("SELECT COUNT(*) FROM media_files").fetchone()[0]
        jobs_count = cursor.execute("SELECT COUNT(*) FROM indexing_jobs").fetchone()[0]
        queued = cursor.execute("SELECT COUNT(*) FROM indexing_jobs WHERE status = 'queued'").fetchone()[0]
        running = cursor.execute("SELECT COUNT(*) FROM indexing_jobs WHERE status = 'running'").fetchone()[0]
        failed = cursor.execute("SELECT COUNT(*) FROM indexing_jobs WHERE status = 'failed'").fetchone()[0]

    return {
        "media_files": media_count,
        "jobs_total": jobs_count,
        "jobs_queued": queued,
        "jobs_running": running,
        "jobs_failed": failed,
    }


def integrity_check():
    with sqlite3.connect(DATABASE_PATH) as connection:
        row = connection.execute("PRAGMA integrity_check;").fetchone()
        sqlite_ok = bool(row and row[0] == "ok")

    vector_tables = []
    vector_ok = True
    try:
        db = lancedb.connect(VECTOR_DB_PATH)
        vector_tables = sorted(db.table_names())
    except Exception:
        vector_ok = False

    return {
        "sqlite_integrity": "ok" if sqlite_ok else "fail",
        "vector_store": "ok" if vector_ok else "fail",
        "vector_tables": vector_tables,
        "database_path": DATABASE_PATH,
    }


def create_backup(label=None):
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"backup_{label}_{ts}" if label else f"backup_{ts}"
    backup_root = os.path.join(PROJECT_ROOT, "data", "backups", name)
    os.makedirs(backup_root, exist_ok=True)

    db_dst = os.path.join(backup_root, "brain.db")
    if os.path.exists(DATABASE_PATH):
        shutil.copy2(DATABASE_PATH, db_dst)

    vector_dst = os.path.join(backup_root, "vector_data")
    if os.path.isdir(VECTOR_DB_PATH):
        shutil.copytree(VECTOR_DB_PATH, vector_dst, dirs_exist_ok=True)

    thumbs_dst = os.path.join(backup_root, "thumbnails")
    if os.path.isdir(THUMBNAIL_PATH):
        shutil.copytree(THUMBNAIL_PATH, thumbs_dst, dirs_exist_ok=True)

    return {
        "backup_path": backup_root,
        "database_copied": os.path.exists(db_dst),
        "vector_copied": os.path.isdir(vector_dst),
        "thumbnails_copied": os.path.isdir(thumbs_dst),
    }

def get_setting(key, default=None):
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT value FROM app_settings WHERE key = ?", (key,))
        row = cursor.fetchone()
        return row[0] if row else default

def set_setting(key, value):
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.cursor()
        cursor.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        connection.commit()

def _on_disk(path):
    return os.path.exists(path)


def list_library():
    """Every file TOBU knows about, with its latest job, grouped by parent folder.

    A file shows up as soon as it is queued, so the Library can show progress
    before indexing finishes.
    """
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        media = {
            r["file_path"]: dict(r)
            for r in connection.execute(
                """
                SELECT id, file_path, file_name, source_type, duration_seconds,
                       added_at, status, language, origin_url
                FROM media_files
                """
            )
        }
        jobs = {
            r["file_path"]: dict(r)
            for r in connection.execute(
                """
                SELECT j.id, j.file_path, j.source_type, j.status, j.stage,
                       j.progress, j.error_message, j.updated_at, j.eta_seconds
                FROM indexing_jobs j
                JOIN (SELECT file_path, MAX(id) AS id FROM indexing_jobs GROUP BY file_path) latest
                  ON latest.id = j.id
                """
            )
        }

    origins = get_origins()
    files = []
    for path in sorted(set(media) | set(jobs)):
        m = media.get(path) or {}
        j = jobs.get(path) or {}
        job_status = j.get("status")
        if job_status in ("queued", "running", "failed"):
            state = job_status
        elif m:
            state = "indexed"
        elif job_status == "done":
            # "done" without a media row means the file was skipped as unchanged or had no content
            state = "empty"
        else:
            state = job_status or "unknown"
        if state == "indexed" and not _on_disk(path):
            # Moved, renamed or deleted outside TOBU (or a drive that is not plugged in)
            state = "missing"
        files.append({
            "file_path": path,
            "file_name": m.get("file_name") or os.path.basename(path),
            "folder": os.path.dirname(path),
            "source_type": m.get("source_type") or j.get("source_type") or _source_type_for(path),
            "duration_seconds": m.get("duration_seconds"),
            "added_at": m.get("added_at"),
            "media_id": m.get("id"),
            "state": state,
            "job_id": j.get("id"),
            "stage": j.get("stage"),
            "progress": j.get("progress"),
            "error_message": j.get("error_message"),
            "eta_seconds": j.get("eta_seconds") if job_status == "running" else None,
            "searchable_so_far": m.get("status") == "indexing",
            "language": m.get("language"),
            "origin_url": m.get("origin_url") or origins.get(path),
        })

    roots = sorted(get_course_folders(), key=len, reverse=True)
    folders = {root: [] for root in roots}  # empty courses stay visible right after adding
    for f in files:
        root = next((r for r in roots if f["file_path"].startswith(r.rstrip(os.sep) + os.sep)), f["folder"])
        f["folder"] = root
        folders.setdefault(root, []).append(f)
    return [
        {"folder": folder, "name": os.path.basename(folder) or folder, "files": items}
        for folder, items in sorted(folders.items(), key=lambda kv: os.path.basename(kv[0]).lower())
    ]


def _source_type_for(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return "pdf"
    if ext in (".md", ".txt"):
        return "note"
    if ext in AUDIO_EXTS:
        return "audio"
    return "video"


def course_files(folder, recursive=True):
    """Supported files under a folder, newest first, so the latest lecture is searchable first."""
    found = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        if not recursive and root != folder:
            continue
        for name in files:
            if name.startswith('.') or os.path.splitext(name)[1].lower() not in SUPPORTED_EXTS:
                continue
            path = os.path.join(root, name)
            try:
                found.append((os.path.getmtime(path), path))
            except OSError:
                pass
    return [p for _, p in sorted(found, reverse=True)]


def set_origin(file_path, url):
    """Remember the web page a downloaded lecture came from."""
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS origins (file_path TEXT PRIMARY KEY, url TEXT NOT NULL)")
        connection.execute("INSERT OR REPLACE INTO origins (file_path, url) VALUES (?, ?)", (os.path.abspath(file_path), url))
        connection.commit()


def get_origins():
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS origins (file_path TEXT PRIMARY KEY, url TEXT NOT NULL)")
        return dict(connection.execute("SELECT file_path, url FROM origins").fetchall())


def is_job_cancelled(job_id):
    with sqlite3.connect(DATABASE_PATH) as connection:
        row = connection.execute("SELECT status FROM indexing_jobs WHERE id = ?", (job_id,)).fetchone()
    return row is None or row[0] == 'cancelled'


def course_root(path):
    """The saved course folder a file belongs to, else its parent folder."""
    path = os.path.abspath(path)
    for root in sorted(get_course_folders(), key=len, reverse=True):
        if path.startswith(root.rstrip(os.sep) + os.sep):
            return root
    return os.path.dirname(path)


def course_document_texts(folder):
    """All indexed slide and note text under a course folder."""
    prefix = folder.rstrip(os.sep) + os.sep
    with sqlite3.connect(DATABASE_PATH) as connection:
        rows = connection.execute(
            """SELECT t.content FROM transcripts_fts t JOIN media_files f ON f.id = t.media_id
               WHERE f.source_type IN ('pdf', 'note') AND f.file_path LIKE ? ESCAPE '\\'""",
            (prefix.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%',),
        ).fetchall()
    return [r[0] for r in rows]


def is_known_path(file_path):
    """True if the file is in the index or the job queue."""
    with sqlite3.connect(DATABASE_PATH) as connection:
        row = connection.execute(
            "SELECT 1 FROM media_files WHERE file_path = ? "
            "UNION SELECT 1 FROM indexing_jobs WHERE file_path = ? LIMIT 1",
            (file_path, file_path),
        ).fetchone()
        return row is not None


def _forget_jobs(cursor, path, folder=False):
    """Drop job history for a file (or everything under a folder).

    A running job is only marked cancelled: the worker still holds it.
    """
    path = os.path.abspath(path)
    where = "file_path = ?" + (" OR file_path LIKE ?" if folder else "")
    args = (path, path.rstrip(os.sep) + os.sep + "%") if folder else (path,)
    cursor.execute(f"DELETE FROM indexing_jobs WHERE ({where}) AND status != 'running'", args)
    cursor.execute(
        f"UPDATE indexing_jobs SET status = 'cancelled', stage = 'cancelled' WHERE ({where}) AND status = 'running'",
        args,
    )


# ── Course folders: folders the user added, remembered across restarts ──

def get_course_folders():
    try:
        return json.loads(get_setting("course_folders", "[]"))
    except (ValueError, TypeError):
        return []


def add_course_folder(folder_path):
    folder_path = os.path.abspath(folder_path)
    folders = get_course_folders()
    if folder_path not in folders:
        set_setting("course_folders", json.dumps(folders + [folder_path]))


def remove_course_folder(folder_path):
    folder_path = os.path.abspath(folder_path)
    set_setting("course_folders", json.dumps([f for f in get_course_folders() if f != folder_path]))
