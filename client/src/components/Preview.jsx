import { useEffect, useMemo, useRef, useState } from 'react';
import { API_BASE, captionsUrl, getLinks, getMediaServeUrl, openMediaNative } from '../api';
import { TYPE_META, typeOf, baseName, folderName, locationLabel, citation, formatTimestamp, isTimed } from '../lib/format';
import PdfPage from './PdfPage';
import Transcript from './Transcript';
import './Preview.css';

const thumbUrl = (p) => `${API_BASE}/media/thumbnail?path=${encodeURIComponent(p)}`;

function openOriginal(url) {
  if (window.electron?.openExternal) window.electron.openExternal(url);
  else window.open(url, '_blank', 'noopener');
}

// The lecture's web page at this moment, where the site supports it.
function atMoment(url, seconds) {
  let u;
  try { u = new URL(url); } catch { return { url, site: null }; }
  const host = u.hostname.replace(/^(www|m)\./, '');
  const t = Math.max(0, Math.floor(seconds || 0));
  if (host === 'youtube.com' || host === 'youtu.be') {
    if (t) u.searchParams.set('t', `${t}s`);
    return { url: u.toString(), site: 'YouTube' };
  }
  if (host === 'vimeo.com') {
    if (t) u.hash = `t=${t}s`;
    return { url: u.toString(), site: 'Vimeo' };
  }
  return { url, site: null };
}

// Right-hand pane for one result: the lecture at the right moment, or the right slide,
// with what links them: the slide on screen now, or the lectures that showed this slide.
export default function Preview({ item, back, onBack, onClose, onOpen }) {
  const t = typeOf(item);
  const meta = TYPE_META[t];
  const timed = isTimed(t);
  const url = getMediaServeUrl(item.file_path);
  const playerRef = useRef(null);
  const stickyRef = useRef(null);
  const bodyRef = useRef(null);

  // The player stays at the top while the transcript scrolls. Keep what gets focus or
  // scrolled to (a Tab to "Play from", a clicked line) out from under it.
  useEffect(() => {
    const sticky = stickyRef.current;
    const body = bodyRef.current;
    if (!sticky || !body || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(() => body.style.setProperty('--player-h', `${sticky.offsetHeight}px`));
    ro.observe(sticky);
    return () => ro.disconnect();
  });
  const [copied, setCopied] = useState(false);
  const [openError, setOpenError] = useState(null);
  const [time, setTime] = useState(null);
  const [links, setLinks] = useState(null);
  const [page, setPage] = useState(t === 'pdf' ? Number(item.start) || 1 : null);
  const loc = locationLabel(item);
  const start = item.start != null ? Number(item.start) : null;
  const shown = item.match_kind === 'shown';
  // Where "Back" should return to: this lecture at the moment playing now, or this page
  const here = () => (timed
    ? { ...item, resume_at: playerRef.current?.currentTime ?? time ?? start }
    : t === 'pdf' ? { ...item, start: page } : item);
  const openNext = (next) => onOpen?.(next, here());

  useEffect(() => {
    let alive = true;
    if (t === 'video' || t === 'pdf') {
      getLinks(item.file_path).then((d) => alive && setLinks(d)).catch(() => {});
    }
    return () => { alive = false; };
  }, [item.file_path, t]);

  const seek = (s, play = true) => {
    const p = playerRef.current;
    if (!p || s == null) return;
    p.currentTime = s;
    if (play) p.play().catch(() => {});
  };

  const copy = async () => {
    const text = item.text ? `"${item.text.trim()}" (${citation(item)})` : citation(item);
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  // The slide on screen at the player's current moment
  const slideNow = useMemo(() => {
    const moments = links?.moments || [];
    const at = time ?? start ?? 0;
    return moments.find((m) => m.start <= at && at < m.end) || null;
  }, [links, time, start]);

  // Lectures that showed the slide page being viewed
  const discussed = t === 'pdf' ? (links?.pages?.[page] || []) : [];

  const Player = t === 'audio' ? 'audio' : 'video';

  return (
    <div className="preview">
      {back && (
        <button type="button" className="link preview-back" onClick={onBack}>
          <span className="material-symbols-outlined" aria-hidden="true">arrow_back</span>
          Back to {back.file_name || baseName(back.file_path)}
          {isTimed(typeOf(back)) && back.resume_at != null && <> at <span className="num">{formatTimestamp(back.resume_at)}</span></>}
          {typeOf(back) === 'pdf' && back.start != null && <>, page <span className="num">{back.start}</span></>}
        </button>
      )}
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

      <div className="preview-body" ref={bodyRef}>
        {item.missing && (
          <div className="notice notice--error" role="alert">
            This file was moved or deleted. Put it back to play it, or remove it in the Library. The passage below is from TOBU’s index.
          </div>
        )}
        {timed && (
          <div className="preview-player" ref={stickyRef}>
            <Player
              ref={playerRef}
              className={t === 'audio' ? 'preview-audio' : 'preview-video'}
              src={url}
              controls
              preload="metadata"
              onLoadedMetadata={(e) => { const at = item.resume_at ?? start; if (at != null) e.currentTarget.currentTime = at; }}
              onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
            />
            {slideNow && (
              <button
                type="button"
                className="preview-slide-now"
                onClick={() => openNext({ file_path: slideNow.pdf_path, file_name: slideNow.file_name, start: slideNow.page, source_type: 'pdf' })}
              >
                <span className="material-symbols-outlined" aria-hidden="true">slideshow</span>
                <span>On screen: <span className="preview-slide-name">{slideNow.file_name}</span>, page <span className="num">{slideNow.page}</span></span>
              </button>
            )}
          </div>
        )}
        {t === 'pdf' && <PdfPage key={item.start} url={url} page={start || 1} onPageChange={setPage} />}

        {(item.text || (shown && item.thumbnail)) && (
          <section className="preview-passage" aria-label="Matching passage">
            <div className="preview-passage-head">
              <span>{shown ? 'Shown on screen' : timed ? 'What was said' : 'Matching passage'}</span>
              {timed && loc && (
                <button type="button" className="preview-time" onClick={() => seek(start)}>
                  <span className="material-symbols-outlined" aria-hidden="true">play_arrow</span>
                  Play from <span className="num">{loc}</span>
                </button>
              )}
              {t === 'pdf' && loc && <span>Page <span className="num">{start}</span></span>}
            </div>
            {item.also_shown && item.screen_text && (
              <p className="preview-also-shown"><span>Also on screen:</span> {item.screen_text}</p>
            )}
            {item.text
              ? <blockquote className={shown ? 'is-screen' : ''}>{item.passage || item.text}</blockquote>
              : <img className="preview-frame" src={thumbUrl(item.thumbnail)} alt={`Frame at ${loc}`} />}
          </section>
        )}

        {t === 'pdf' && discussed.length > 0 && (
          <section className="preview-links" aria-label="Where this slide was discussed">
            <h3>Page <span className="num">{page}</span> in lectures</h3>
            <ul>
              {discussed.map((m) => (
                <li key={`${m.video_path}-${m.start}`}>
                  <button type="button" className="link" onClick={() => openNext({ file_path: m.video_path, file_name: m.file_name, start: m.start, source_type: 'video' })}>
                    <span className="num">{formatTimestamp(m.start)}</span> in {m.file_name}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        <div className="preview-actions">
          <button type="button" className="btn" onClick={copy}>
            <span className="material-symbols-outlined" aria-hidden="true">{copied ? 'check' : 'content_copy'}</span>
            {copied ? 'Copied' : 'Copy quote with source'}
          </button>
          <button type="button" className="btn btn--quiet" onClick={() => { setOpenError(null); openMediaNative(item.file_path).catch((err) => setOpenError(err.response?.data?.error?.message || 'The file could not be opened. It may have been moved or deleted.')); }}>
            <span className="material-symbols-outlined" aria-hidden="true">open_in_new</span>
            Open file
          </button>
          {item.origin_url && (() => {
            const web = atMoment(item.origin_url, timed ? start : 0);
            return (
              <button type="button" className="btn btn--quiet" onClick={() => openOriginal(web.url)}>
                <span className="material-symbols-outlined" aria-hidden="true">link</span>
                {web.site ? `Watch on ${web.site}` : 'Original page'}
              </button>
            );
          })()}
          {timed && (
            <a className="btn btn--quiet" href={captionsUrl(item.file_path, 'srt')} download>
              <span className="material-symbols-outlined" aria-hidden="true">closed_caption</span>
              Captions
            </a>
          )}
        </div>

        {openError && <div className="notice notice--error" role="alert">{openError}</div>}

        {timed && <Transcript filePath={item.file_path} time={time} onSeek={(s) => seek(s)} />}
      </div>
    </div>
  );
}
