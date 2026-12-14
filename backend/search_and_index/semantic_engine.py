
from sentence_transformers import SentenceTransformer
import lancedb
import json
import pandas as pd
import os

if __package__:
    from backend.search_and_index import model_downloader
    from backend.search_and_index.model_downloader import MODELS, load_on_gpu_or_cpu, run_on_gpu_or_cpu
else:
    import model_downloader
    from model_downloader import MODELS, load_on_gpu_or_cpu, run_on_gpu_or_cpu

MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
import sys
if getattr(sys, 'frozen', False):
    import os
    PROJECT_ROOT = os.path.expanduser("~/.tobu")
    os.makedirs(PROJECT_ROOT, exist_ok=True)
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(MODULE_DIR, "..", ".."))
VECTOR_DB_PATH = os.path.join(PROJECT_ROOT, "data", "database", "vector_data")

# Loaded on first use, one per text model (English, all languages)
_MODELS = {}


def get_model(key=None):
    """The text model the library's vectors were made with, unless key names another."""
    key = key or model_downloader.indexed_semantic_key()
    if key not in _MODELS:
        path = MODELS[key]["path"]
        if not os.path.exists(path):
            raise RuntimeError(f"The search model is not downloaded ({path}). Open TOBU once while online.")
        _MODELS[key] = load_on_gpu_or_cpu(
            lambda device: SentenceTransformer(path, device=device, model_kwargs={"local_files_only": True}))
    return _MODELS[key]


def _delete_rows_by_media_id(table, media_id):
    table.delete(f"media_id = {int(media_id)}")


#converts text to embedding
def embed(sentences, key=None):
    embeddings = run_on_gpu_or_cpu(get_model(key), lambda m: m.encode(sentences, normalize_embeddings=True, batch_size=64))
    return embeddings.tolist()


def library_needs_reencoding():
    """The student chose another search language and its model is downloaded."""
    wanted = model_downloader.semantic_key()
    return wanted != model_downloader.indexed_semantic_key() and model_downloader.is_ready(wanted)


def reencode_library(db_path=VECTOR_DB_PATH, cancelled=lambda: False):
    """Re-encodes every passage and summary with the chosen text model, from the text
    stored beside each vector: no file is transcribed or read again. Then search and
    indexing switch to that model. Returns the number of vectors re-encoded, or None
    when cancelled (a new file arrived; the worker tries again when the queue is empty)."""
    if __package__:
        from backend.search_and_index.sql_database import set_setting
    else:
        from sql_database import set_setting
    key = model_downloader.semantic_key()
    db = lancedb.connect(db_path)
    names = db.table_names()
    new_tables = {}
    for table_name, text_field in (("semantic_segments", "context"), ("summary_segments", "summary")):
        if table_name not in names:
            continue
        frame = db.open_table(table_name).to_pandas()
        texts = [str(t or "") for t in frame[text_field].tolist()]
        vectors = []
        for i in range(0, len(texts), 256):
            if cancelled():
                return None
            vectors.extend(embed(texts[i:i + 256], key=key))
        frame["vector"] = vectors
        new_tables[table_name] = frame
    # Written only once every table is encoded, so a cancelled run leaves the library as it was.
    for table_name, frame in new_tables.items():
        db.create_table(table_name, data=frame, mode="overwrite")
    set_setting("semantic_index_model", key)
    _MODELS.clear()  # free the old model
    return sum(len(f) for f in new_tables.values())
    


def sentence_window(data,window_size=3):
    final_list=[]
    chunks = [seg["text"] for seg in data]
    n=len(chunks)
    
    
    for text in range(0,n):
        starting_index=max(0,text-(window_size//2))
        ending_index=min(n,text+(window_size//2)+1) 
        window_list=chunks[starting_index:ending_index]
        final_list.append(window_list)

    return final_list
def save_to_vector_db(media_id, file_name, file_path, transcript_data, summary=None, db_path=VECTOR_DB_PATH):

    
    
    windowed_text_lists = sentence_window(transcript_data)

    texts_to_embed = [" ".join(window) for window in windowed_text_lists]

    #generate the embedding
    
    embeddings = embed(texts_to_embed)

    

    #map data

    data = []
    for i in range(len(windowed_text_lists)):
        # Force float to avoid LanceDB/Arrow schema mismatch between int (pages) and float (timestamps)
        location_start = float(transcript_data[i].get("start") or transcript_data[i].get("page") or 0.0)
        location_end = float(transcript_data[i].get("end") or transcript_data[i].get("page") or 0.0)

        data.append({
            "vector" : embeddings[i],
            "text" : transcript_data[i]["text"],
            "context": texts_to_embed[i],
            "start" : location_start,
            "end":location_end,
            "file_name": file_name,
            "file_path":file_path,
            "media_id" : media_id

        })

    if not data:
        print(f" No valid segments:{file_name}")
        return
    
    # storing the data in lancedb

    db = lancedb.connect(db_path)
    table_name = "semantic_segments"

    if table_name in db.table_names():
        table = db.open_table(table_name)
        _delete_rows_by_media_id(table, media_id)
        table.add(data)
    else:
        db.create_table(table_name,data=data)


def semantic_search(query, limit, db_path=VECTOR_DB_PATH):
    db = lancedb.connect(db_path)
    if "semantic_segments" not in db.table_names():
        return []
    table = db.open_table("semantic_segments")

    query_vector = embed([query])[0]

    results = table.search(query_vector).limit(limit).to_pandas()

    formatted_results = []
    for _, r in results.iterrows():
        formatted_results.append({
            "file_name": r["file_name"],
            "file_path": r["file_path"],
            "start": r["start"],
            "end": r.get("end", r["start"]), 
            "text": r["text"],
            "score": r["_distance"],
            # Unit vectors: squared L2 distance d = 2 - 2 cos
            "similarity": 1.0 - float(r["_distance"]) / 2.0,
        })
        
    return formatted_results

    
def save_summary_vector(media_id,file_name,summary,db_path = VECTOR_DB_PATH):
    db = lancedb.connect(db_path)
    table_name = "summary_segments"

    embedding = embed([summary])[0]

    data = [{
        "vector": embedding,
        "summary": summary,
        "file_name": file_name,
        "media_id": media_id
    }]

    if table_name in db.table_names():
        table = db.open_table(table_name)
        _delete_rows_by_media_id(table, media_id)
        table.add(data)
    else:
        db.create_table(table_name, data=data)

def file_search(query,limit=5,db_path=VECTOR_DB_PATH):
    db = lancedb.connect(db_path)
    if "summary_segments" not in db.table_names():
        return []
    table = db.open_table("summary_segments")
    
    query_vector = embed([query])[0]

    results = table.search(query_vector).limit(limit).to_pandas()

    records = results.to_dict(orient="records")
    for r in records:
        r.pop("vector", None)
    return records

    





