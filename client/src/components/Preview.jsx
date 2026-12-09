import { useRef, useState } from 'react';
import { getMediaServeUrl, openMediaNative } from '../api';
import { TYPE_META, typeOf, baseName, folderName, locationLabel, citation } from '../lib/format';
import PdfPage from './PdfPage';
import './Preview.css';

// Right-hand pane for one search result: the lecture at the right moment, or the right slide.
export default function Preview({ item, onClose }) {
  const t = typeOf(item);
  const meta = TYPE_META[t];
  const url = getMediaServeUrl(item.file_path);
  const videoRef = useRef(null);
  const [copied, setCopied] = useState(false);
  const loc = locationLabel(item);
  const start = item.start != null ? Number(item.start) : null;

  const jump = () => {
    const v = videoRef.current;
    if (v && start != null) { v.currentTime = start; v.play(); }
  };

  const copy = async () => {
    const text = item.text ? `"${item.text.trim()}" (${citation(item)})` : citation(item);
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="preview">
      <header className="preview-head">
        <div className="preview-title">
          <h2>{item.file_name || baseName(item.file_path)}</h2>
          <p>
            <span>{meta.label}</span>
            {folderName(item.file_path) && <span>{folderName(item.file_path)}</span>}
          </p>
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close preview">
          <span className="material-symbols-outlined" aria-hidden="true">close</span>
        </button>
      </header>

      <div className="preview-body">
        {t === 'video' && (
          <video
            ref={videoRef}
            className="preview-video"
            src={url}
            controls
            preload="metadata"
            onLoadedMetadata={(e) => { if (start != null) e.currentTarget.currentTime = start; }}
          />
        )}
        {t === 'pdf' && <PdfPage url={url} page={start || 1} />}

        {item.text && (
          <section className="preview-passage" aria-label="Matching passage">
            <div className="preview-passage-head">
              <span>{t === 'video' ? 'What was said' : 'Matching passage'}</span>
              {t === 'video' && loc && (
                <button type="button" className="preview-time" onClick={jump}>
                  <span className="material-symbols-outlined" aria-hidden="true">play_arrow</span>
                  Play from <span className="num">{loc}</span>
                </button>
              )}
              {t === 'pdf' && loc && <span>Page <span className="num">{start}</span></span>}
            </div>
            <blockquote>{item.text}</blockquote>
          </section>
        )}

        <div className="preview-actions">
          <button type="button" className="btn" onClick={copy}>
            <span className="material-symbols-outlined" aria-hidden="true">{copied ? 'check' : 'content_copy'}</span>
            {copied ? 'Copied' : 'Copy quote with source'}
          </button>
          <button type="button" className="btn btn--quiet" onClick={() => openMediaNative(item.file_path)}>
            <span className="material-symbols-outlined" aria-hidden="true">open_in_new</span>
            Open file
          </button>
        </div>
      </div>
    </div>
  );
}
