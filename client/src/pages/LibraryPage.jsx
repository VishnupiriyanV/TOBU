import { useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import {
  browseFile, browseFolder, ingestFile, ingestFolder,
  reindexFile, deleteFile, retryJob, removeFolder,
} from '../api';
import { TYPE_META, typeOf, formatDuration, stageLabel } from '../lib/format';
import './LibraryPage.css';

function FileState({ file, onRetry }) {
  switch (file.state) {
    case 'indexed':
      return <span className="state state--ok">Ready</span>;
    case 'running':
      return (
        <span className="state state--busy">
          <span className="state-bar"><span style={{ width: `${file.progress || 0}%` }} /></span>
          {stageLabel(file.stage)}
        </span>
      );
    case 'queued':
      return <span className="state state--muted">Waiting</span>;
    case 'failed':
      return (
        <span className="state state--err" title={file.error_message || ''}>
          Failed
          <button className="state-retry" onClick={onRetry}>Retry</button>
        </span>
      );
    case 'empty':
      return <span className="state state--muted" title="No speech or text was found in this file">No text found</span>;
    default:
      return <span className="state state--muted">{file.state}</span>;
  }
}

export default function LibraryPage() {
  const { folders, stats, offline, refresh } = useOutletContext();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const [confirm, setConfirm] = useState(null); // folder pending removal

  const act = async (fn, okMsg) => {
    setBusy(true);
    setNotice(null);
    try {
      const msg = await fn();
      if (msg || okMsg) setNotice({ type: 'ok', text: msg || okMsg });
    } catch (err) {
      setNotice({ type: 'err', text: err.response?.data?.error?.message || err.message });
    } finally {
      setBusy(false);
      refresh();
    }
  };

  const addFolder = () => act(async () => {
    const { path } = await browseFolder();
    if (!path) return null;
    const r = await ingestFolder(path, true);
    return r.queued
      ? `Added ${r.queued} file${r.queued === 1 ? '' : 's'}. Indexing runs in the background, and new files in this folder are picked up automatically.`
      : 'Course added. No new lectures, PDFs or notes found yet. New files dropped in this folder are picked up automatically.';
  });

  const addFile = () => act(async () => {
    const { path } = await browseFile();
    if (!path) return null;
    await ingestFile(path);
    return 'File added. Indexing runs in the background.';
  });

  const doRemoveFolder = (folder) => act(async () => {
    setConfirm(null);
    const r = await removeFolder(folder.folder);
    if (!r.success) throw new Error('Could not remove this course.');
    return `Removed “${folder.name}” from TOBU. Your files on disk were not touched.`;
  });

  const totalHours = (folders || [])
    .flatMap((f) => f.files)
    .reduce((s, f) => s + (f.duration_seconds || 0), 0) / 3600;

  return (
    <div className="library">
      <header className="library-head">
        <div>
          <h1>Library</h1>
          <p>
            {stats.total
              ? `${folders.length} course${folders.length === 1 ? '' : 's'} · ${stats.total} files${totalHours >= 0.1 ? ` · ${totalHours.toFixed(1)} h of lectures` : ''}`
              : 'One folder per course works best: lecture recordings, slides and notes together.'}
          </p>
        </div>
        <div className="library-actions">
          <button className="btn" onClick={addFile} disabled={busy || offline}>
            <span className="material-symbols-outlined">note_add</span>Add file
          </button>
          <button className="btn btn--primary" onClick={addFolder} disabled={busy || offline}>
            <span className="material-symbols-outlined">create_new_folder</span>Add course folder
          </button>
        </div>
      </header>

      {notice && (
        <div className={notice.type === 'err' ? 'error-banner' : 'library-notice'}>
          <span className="material-symbols-outlined">{notice.type === 'err' ? 'error' : 'check_circle'}</span>
          {notice.text}
        </div>
      )}

      {offline && (
        <div className="error-banner">
          <span className="material-symbols-outlined">cloud_off</span>
          Can't reach the TOBU engine. Start the backend and this page will update.
        </div>
      )}

      {folders && folders.length === 0 && !offline && (
        <div className="empty library-empty">
          <span className="material-symbols-outlined">school</span>
          <h2>No courses yet</h2>
          <p>Add a folder with your lecture videos (.mp4, .mkv, .mov…), slides (.pdf) and notes (.md, .txt). TOBU transcribes and indexes them on this computer. Nothing is uploaded.</p>
          <button className="btn btn--primary" onClick={addFolder} disabled={busy}>
            <span className="material-symbols-outlined">create_new_folder</span>Add course folder
          </button>
        </div>
      )}

      <div className="library-list">
        {(folders || []).map((folder) => {
          const ready = folder.files.filter((f) => f.state === 'indexed').length;
          return (
            <section key={folder.folder} className="course">
              <header className="course-head">
                <span className="material-symbols-outlined">folder</span>
                <div className="course-title">
                  <h2>{folder.name}</h2>
                  <p title={folder.folder}>{folder.folder}</p>
                </div>
                <span className="course-count">{ready}/{folder.files.length} ready</span>
                {confirm === folder.folder ? (
                  <span className="course-confirm">
                    Remove from TOBU?
                    <button className="btn btn--danger" onClick={() => doRemoveFolder(folder)}>Remove</button>
                    <button className="btn btn--ghost" onClick={() => setConfirm(null)}>Cancel</button>
                  </span>
                ) : (
                  <>
                  <button
                    className="icon-btn"
                    title="Scan for new files"
                    disabled={busy}
                    onClick={() => act(async () => {
                      const r = await ingestFolder(folder.folder, true);
                      return r.queued ? `Found ${r.queued} new file${r.queued === 1 ? '' : 's'} in ${folder.name}.` : `${folder.name} is up to date.`;
                    })}
                  >
                    <span className="material-symbols-outlined">sync</span>
                  </button>
                  <button className="icon-btn" title="Remove course from TOBU" onClick={() => setConfirm(folder.folder)}>
                    <span className="material-symbols-outlined">delete</span>
                  </button>
                  </>
                )}
              </header>

              <ul className="course-files">
                {folder.files.map((file) => {
                  const t = typeOf(file);
                  const meta = TYPE_META[t];
                  return (
                    <li key={file.file_path} className="file-row">
                      <span className={`material-symbols-outlined ${meta.className}`}>{meta.icon}</span>
                      <span className="file-name" title={file.file_path}>
                        {file.file_name}
                        {file.state === 'failed' && file.error_message && (
                          <small className="file-error">{file.error_message}</small>
                        )}
                      </span>
                      <span className="file-meta">{t === 'video' ? formatDuration(file.duration_seconds) : meta.label}</span>
                      <FileState
                        file={file}
                        onRetry={() => act(() => retryJob(file.job_id).then(() => null))}
                      />
                      <span className="file-actions">
                        <button
                          className="icon-btn"
                          title="Index again"
                          onClick={() => act(() => reindexFile(file.file_path).then(() => `Re-indexing ${file.file_name}.`))}
                        >
                          <span className="material-symbols-outlined">refresh</span>
                        </button>
                        <button
                          className="icon-btn"
                          title="Remove from TOBU (file stays on disk)"
                          onClick={() => act(() => deleteFile(file.file_path).then(() => `Removed ${file.file_name}.`))}
                        >
                          <span className="material-symbols-outlined">close</span>
                        </button>
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })}
      </div>
    </div>
  );
}
