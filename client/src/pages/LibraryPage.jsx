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
          <span className="state-track" aria-hidden="true">
            <span style={{ transform: `scaleX(${(file.progress || 0) / 100})` }} />
          </span>
          <span>{stageLabel(file.stage)}</span>
          <span className="num">{Math.round(file.progress || 0)}%</span>
        </span>
      );
    case 'queued':
      return <span className="state">Waiting</span>;
    case 'failed':
      return (
        <span className="state state--err">
          Failed
          <button type="button" className="link" onClick={onRetry}>Retry</button>
        </span>
      );
    case 'empty':
      return <span className="state" title="No speech or text was found in this file">No text found</span>;
    default:
      return <span className="state">{file.state}</span>;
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
        <h1>Library</h1>
        <div className="library-actions">
          <button type="button" className="btn" onClick={addFile} disabled={busy || offline}>
            Add file
          </button>
          <button type="button" className="btn btn--primary" onClick={addFolder} disabled={busy || offline}>
            Add course folder
          </button>
        </div>
      </header>

      {stats.total > 0 ? (
        <dl className="library-figures">
          <div><dt>Courses</dt><dd className="num">{folders.length}</dd></div>
          <div><dt>Files</dt><dd className="num">{stats.total}</dd></div>
          {totalHours >= 0.1 && <div><dt>Hours of lectures</dt><dd className="num">{totalHours.toFixed(1)}</dd></div>}
        </dl>
      ) : (
        <p className="library-lede">One folder per course works best: lecture recordings, slides and notes together.</p>
      )}

      {notice && (
        <div className={`notice ${notice.type === 'err' ? 'notice--error' : ''}`} role={notice.type === 'err' ? 'alert' : 'status'}>
          <span className="material-symbols-outlined" aria-hidden="true">{notice.type === 'err' ? 'error' : 'check'}</span>
          {notice.text}
        </div>
      )}

      {offline && (
        <div className="notice notice--error" role="alert">
          <span className="material-symbols-outlined" aria-hidden="true">cloud_off</span>
          TOBU’s engine is not running. Start the backend and this page will update.
        </div>
      )}

      {folders && folders.length === 0 && !offline && (
        <div className="empty">
          <h2>No courses yet</h2>
          <p>Add a folder with your lecture videos (.mp4, .mkv, .mov), slides (.pdf) and notes (.md, .txt). TOBU transcribes and indexes them on this computer. Nothing is uploaded.</p>
          <button type="button" className="btn btn--primary" onClick={addFolder} disabled={busy}>
            Add course folder
          </button>
        </div>
      )}

      {!folders && !offline && (
        <div className="course" aria-hidden="true">
          <span className="skeleton" style={{ width: '12em', height: '1.4em' }} />
          {[0, 1, 2].map((i) => <span key={i} className="skeleton library-skeleton-row" />)}
        </div>
      )}

      {(folders || []).map((folder) => {
        const ready = folder.files.filter((f) => f.state === 'indexed').length;
        return (
          <section key={folder.folder} className="course" aria-labelledby={`course-${folder.folder}`}>
            <header className="course-head">
              <div className="course-title">
                <h2 id={`course-${folder.folder}`}>{folder.name}</h2>
                <p title={folder.folder}>{folder.folder}</p>
              </div>
              <span className="course-count"><span className="num">{ready}</span> of <span className="num">{folder.files.length}</span> ready</span>
              {confirm === folder.folder ? (
                <span className="course-confirm">
                  Remove from TOBU? Files on disk stay.
                  <button type="button" className="btn btn--danger" onClick={() => doRemoveFolder(folder)}>Remove</button>
                  <button type="button" className="btn btn--quiet" onClick={() => setConfirm(null)}>Cancel</button>
                </span>
              ) : (
                <span className="course-tools">
                  <button
                    type="button"
                    className="icon-btn"
                    title="Scan for new files"
                    aria-label={`Scan ${folder.name} for new files`}
                    disabled={busy}
                    onClick={() => act(async () => {
                      const r = await ingestFolder(folder.folder, true);
                      return r.queued ? `Found ${r.queued} new file${r.queued === 1 ? '' : 's'} in ${folder.name}.` : `${folder.name} is up to date.`;
                    })}
                  >
                    <span className="material-symbols-outlined" aria-hidden="true">sync</span>
                  </button>
                  <button
                    type="button"
                    className="icon-btn"
                    title="Remove course from TOBU"
                    aria-label={`Remove ${folder.name} from TOBU`}
                    onClick={() => setConfirm(folder.folder)}
                  >
                    <span className="material-symbols-outlined" aria-hidden="true">delete</span>
                  </button>
                </span>
              )}
            </header>

            {folder.files.length > 0 && (
              <table className="files">
                <thead>
                  <tr>
                    <th scope="col">File</th>
                    <th scope="col">Kind</th>
                    <th scope="col" className="files-len">Length</th>
                    <th scope="col">State</th>
                    <th scope="col"><span className="visually-hidden">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {folder.files.map((file) => {
                    const t = typeOf(file);
                    return (
                      <tr key={file.file_path}>
                        <td className="files-name" title={file.file_path}>
                          {file.file_name}
                          {file.state === 'failed' && file.error_message && (
                            <small className="files-error">{file.error_message}</small>
                          )}
                        </td>
                        <td className="files-kind">{TYPE_META[t].label}</td>
                        <td className="files-len num">{t === 'video' ? formatDuration(file.duration_seconds) : ''}</td>
                        <td>
                          <FileState
                            file={file}
                            onRetry={() => act(() => retryJob(file.job_id).then(() => null))}
                          />
                        </td>
                        <td className="files-actions">
                          <button
                            type="button"
                            className="icon-btn"
                            title="Index again"
                            aria-label={`Index ${file.file_name} again`}
                            onClick={() => act(() => reindexFile(file.file_path).then(() => `Re-indexing ${file.file_name}.`))}
                          >
                            <span className="material-symbols-outlined" aria-hidden="true">refresh</span>
                          </button>
                          <button
                            type="button"
                            className="icon-btn"
                            title="Remove from TOBU (file stays on disk)"
                            aria-label={`Remove ${file.file_name} from TOBU`}
                            onClick={() => act(() => deleteFile(file.file_path).then(() => `Removed ${file.file_name}.`))}
                          >
                            <span className="material-symbols-outlined" aria-hidden="true">close</span>
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </section>
        );
      })}
    </div>
  );
}
