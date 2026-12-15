import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useOutletContext, useSearchParams } from 'react-router-dom';
import { API_BASE, searchHybrid, searchImage, searchTimeline } from '../api';
import { TYPE_META, typeOf, baseName, folderName, formatTimestamp, isTimed } from '../lib/format';
import Preview from '../components/Preview';
import Timeline from '../components/Timeline';
import Mascot from '../components/Mascot';
import { setLastSearch } from '../lib/lastSearch';
import './SearchPage.css';

const TYPE_FILTERS = [
  { value: null, label: 'Everything' },
  { value: 'video', label: 'Lectures', types: ['video', 'audio'] },
  { value: 'pdf', label: 'Slides', types: ['pdf'] },
  { value: 'note', label: 'Notes', types: ['note'] },
];
const typesFor = (v) => TYPE_FILTERS.find((f) => f.value === v)?.types || null;

// A passage is a close match when its words were found (spoken or on screen), or its
// meaning is near the question. Fused (RRF) scores can't tell: the best of nothing still
// ranks first. Measured on a real library: on-topic questions score 0.45 to 0.82 similarity,
// off-topic 0.22 to 0.31. Frame matches (pictures) can't be judged alone: a right frame and
// a random one score alike, so they count only alongside close text.
const CLOSE_MEANING = 0.38;
const wordsFound = (r) => r.keyword_rank != null || r.matched_by?.some((m) => m === 'keyword' || m === 'screen');
const closeText = (r) => wordsFound(r) || (r.matched_by?.includes('semantic') && (r.similarity ?? 0) >= CLOSE_MEANING);
const isFrameOnly = (r) => r.matched_by?.length === 1 && r.matched_by[0] === 'frame';

// The same lecture added in two courses (or once from a folder, once from a link) is
// transcribed twice, so the passage comes up twice a few seconds apart. Show it once and
// name the other courses. Copies are recordings of the same length (within 2 s) with hits
// within 15 s; slides and notes are copies by name and page. One still on disk wins.
const SAME_LENGTH = 2;
const SAME_MOMENT = 15;
function mergeCopies(items, lengthOf) {
  const out = [];
  const sameAs = (a, b) => {
    if (a.match_kind !== b.match_kind || typeOf(a) !== typeOf(b)) return false;
    if (isTimed(typeOf(a))) {
      const la = lengthOf(a.file_path);
      const lb = lengthOf(b.file_path);
      const sameRecording = la && lb ? Math.abs(la - lb) <= SAME_LENGTH : a.file_name === b.file_name;
      return sameRecording && Math.abs(Number(a.start) - Number(b.start)) <= SAME_MOMENT;
    }
    return a.file_name === b.file_name && a.start === b.start;
  };
  for (const it of items) {
    const i = out.findIndex((k) => k.file_path !== it.file_path && sameAs(k, it));
    if (i < 0) { out.push({ ...it, also_in: [] }); continue; }
    const kept = out[i];
    const other = folderName(it.file_path);
    if (kept.missing && !it.missing) {
      out[i] = { ...it, also_in: [...kept.also_in, folderName(kept.file_path)] };
    } else if (!kept.also_in.includes(other) && other !== folderName(kept.file_path)) {
      kept.also_in.push(other);
    }
  }
  return out;
}

const EXAMPLES = [
  'where was backpropagation explained?',
  'definition of entropy',
  'what is on the exam',
];

// Example searches from the student's own lecture titles ("Lecture 2 - Branching and
// Iteration.mp4" gives "branching and iteration"), so a first click finds something.
// Generic examples only when the titles say nothing (Recording 2026-12-10.ogg, IMG_0042.mp4).
function examplesFrom(folders) {
  const topics = [];
  (folders || []).forEach((f) => f.files.forEach((x) => {
    if (x.state !== 'indexed') return;
    const topic = (x.file_name || '')
      .replace(/\.[^.]+$/, '')
      .replace(/^(lecture|lec|week|class|session|part|chapter|unit|module)?\s*[\d.]+\s*[-–:.)]?\s*/i, '')
      .replace(/\b(slides?|notes?|recording|lecture|handout)\b/gi, '')
      .replace(/[_\s]+/g, ' ')
      .replace(/[^\p{L}\p{N}\s,'-]/gu, '')
      .split(',')[0]
      .trim()
      .toLowerCase();
    const words = topic.split(' ').filter((w) => /\p{L}{3,}/u.test(w));
    if (words.length >= 2 && !/\d{3,}/.test(topic) && !topics.includes(topic)) topics.push(topic);
  }));
  return topics.length >= 2 ? topics.slice(0, 3) : EXAMPLES;
}

function Highlight({ text, query }) {
  const words = query.toLowerCase().split(/\s+/).filter((w) => w.length > 2);
  if (!words.length) return text;
  const re = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi');
  return text.split(re).map((part, i) =>
    i % 2 ? <mark key={i}>{part}</mark> : part
  );
}

// The locator: where in the file the hit is. Figures in mono, words in the body face.
function Locator({ item }) {
  const t = typeOf(item);
  if (isTimed(t) && item.start != null) return <span className="num">{formatTimestamp(Number(item.start))}</span>;
  if (t === 'pdf' && item.start != null) return <span>p. <span className="num">{item.start}</span></span>;
  return <span className="locator-word">{TYPE_META[t].label.toLowerCase()}</span>;
}

export default function SearchPage() {
  const { folders, stats } = useOutletContext();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState('');
  const [lastQuery, setLastQuery] = useState('');
  const [type, setType] = useState(params.get('type') || null);
  const [course, setCourse] = useState(params.get('course') || '');
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState(null);
  const [showWeak, setShowWeak] = useState(false);
  const [view, setView] = useState(params.get('view') === 'timeline' ? 'timeline' : 'moments');
  const [timeline, setTimeline] = useState(null);
  const [imageQuery, setImageQuery] = useState(null);
  const [opened, setOpened] = useState(null);
  const [trail, setTrail] = useState([]); // previews to go back to, newest last
  const inputRef = useRef(null);
  const fileRef = useRef(null);
  const searchId = useRef(0);

  // Searches are linkable: #/?q=entropy&type=pdf runs on load, and Back/Forward or a
  // link to another search shows that search (filters included), not the last one.
  useEffect(() => {
    const q = params.get('q') || '';
    const t = params.get('type') || null;
    const c = params.get('course') || '';
    const v = params.get('view') === 'timeline' ? 'timeline' : 'moments';
    if (q === lastQuery && t === type && c === course && v === view) return;
    setType(t);
    setCourse(c);
    setView(v);
    if (q) { setQuery(q); runSearch(q, t, c, v); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  // "/" focuses search from anywhere
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === '/' && document.activeElement !== inputRef.current) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const runSearch = async (q = query, t = type, c = course, v = view) => {
    if (!q.trim()) return;
    const id = ++searchId.current;  // a slower earlier search must not overwrite this one
    setLoading(true);
    setError(null);
    setSelected(null);
    setOpened(null);
    setTrail([]);
    setShowWeak(false);
    setImageQuery(null);
    try {
      const payload = { query: q.trim(), limit: 30, source_types: typesFor(t), folders: c ? [c] : null };
      const data = await (v === 'timeline' ? searchTimeline(payload) : searchHybrid(payload));
      if (id !== searchId.current) return;
      if (v === 'timeline') {
        setTimeline(data.files || []);
        setResults(null);
      } else {
        setResults(data.items || []);
        setTimeline(null);
      }
      setLastQuery(q.trim());
      const next = { q: q.trim() };
      if (t) next.type = t;
      if (c) next.course = c;
      if (v === 'timeline') next.view = 'timeline';
      setParams(next, { replace: true });
      setLastSearch(new URLSearchParams(next).toString());
    } catch (err) {
      if (id !== searchId.current) return;
      setResults(null);
      setError(
        err.response
          ? err.response.data?.error?.message || 'Search failed. Check that the AI models are downloaded.'
          : 'TOBU’s engine is not running. Start the backend, then search again.'
      );
    } finally {
      if (id === searchId.current) setLoading(false);
    }
  };

  // A filter applies to what is in the box now, even if Enter wasn't pressed
  const typedQuery = () => query.trim() || lastQuery;
  const pickType = (t) => { setType(t); if (typedQuery()) runSearch(typedQuery(), t, course); };
  const pickCourse = (c) => { setCourse(c); if (typedQuery()) runSearch(typedQuery(), type, c); };
  const pickView = (v) => { setView(v); if (typedQuery()) runSearch(typedQuery(), type, course, v); };
  const tryExample = (q) => { setQuery(q); runSearch(q); };

  // Search with a picture: a screenshot, a textbook figure, a photo of the board
  const runImage = async (file) => {
    if (!file || !file.type.startsWith('image/')) return;
    const id = ++searchId.current;
    setLoading(true);
    setError(null);
    setSelected(null);
    setOpened(null);
    setTrail([]);
    setShowWeak(false);
    setTimeline(null);
    try {
      const data = await searchImage(file);
      if (id !== searchId.current) return;
      setResults(data.items || []);
      setImageQuery(file.name || 'your picture');
      setLastQuery('');
    } catch (err) {
      if (id !== searchId.current) return;
      setResults(null);
      setError(err.response?.data?.error?.message || 'TOBU’s engine is not running. Start the backend, then search again.');
    } finally {
      if (id === searchId.current) setLoading(false);
    }
  };

  const onPaste = (e) => {
    const file = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith('image/'));
    if (file) { e.preventDefault(); runImage(file); }
  };

  // Recording lengths from the library, to tell copies of one lecture apart from others
  const lengths = useMemo(() => {
    const m = new Map();
    (folders || []).forEach((f) => f.files.forEach((x) => m.set(x.file_path, x.duration_seconds)));
    return m;
  }, [folders]);

  const { strong, weak } = useMemo(() => {
    const all = imageQuery ? (results || []) : mergeCopies(results || [], (p) => lengths.get(p));
    if (imageQuery) return { strong: all, weak: [] };
    const anyClose = all.some(closeText);
    const close = (r) => closeText(r) || (anyClose && isFrameOnly(r));
    return { strong: all.filter(close), weak: all.filter((r) => !close(r)) };
  }, [results, imageQuery, lengths]);
  const shown = showWeak ? [...strong, ...weak] : strong;
  const libraryEmpty = folders && stats.total === 0;
  const count = showWeak ? shown.length : strong.length;
  const onlyLoose = Boolean(results?.length) && strong.length === 0;

  // Arrow keys move through results
  const onListKey = (e) => {
    if (!shown.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const dir = e.key === 'ArrowDown' ? 1 : -1;
      const next = Math.max(0, Math.min(shown.length - 1, (selected ?? -1) + dir));
      select(next);
      // Keep keyboard focus on the highlighted row
      e.currentTarget.querySelectorAll('.hit')[next]?.focus();
    }
  };

  const current = opened || (selected != null ? shown[selected] : null);
  const select = (i) => { setOpened(null); setTrail([]); setSelected(i); };
  const closePreview = () => { setOpened(null); setTrail([]); setSelected(null); };
  // From a lecture to the slide on screen (or back): remember where we were
  const openFrom = (next, from) => { if (from) setTrail((t) => [...t, from]); setOpened(next); };
  const goBack = () => { setOpened(trail[trail.length - 1]); setTrail((t) => t.slice(0, -1)); };

  // Escape closes the preview (in the search box it first clears the text, as usual)
  useEffect(() => {
    if (!current) return undefined;
    const onKey = (e) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      if (e.target === inputRef.current && inputRef.current.value) return;
      if (e.target.closest?.('select')) return;
      if (trail.length) goBack(); else closePreview();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  return (
    <div className="search">
      <section className="search-index" onKeyDown={onListKey} aria-label="Search">
        <form
          className="search-form"
          onSubmit={(e) => { e.preventDefault(); runSearch(); }}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { const f = e.dataTransfer.files?.[0]; if (f?.type.startsWith('image/')) { e.preventDefault(); runImage(f); } }}
        >
          <label htmlFor="search-q" className="visually-hidden">Search your library</label>
          <input
            id="search-q"
            ref={inputRef}
            type="search"
            name="q"
            autoComplete="off"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onPaste={onPaste}
            placeholder="Ask your lectures, slides and notes"
          />
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="visually-hidden"
            tabIndex={-1}
            aria-hidden="true"
            onChange={(e) => { runImage(e.target.files?.[0]); e.target.value = ''; }}
          />
          <button type="button" className="icon-btn search-image" onClick={() => fileRef.current?.click()} aria-label="Search with a picture" title="Search with a picture (or paste one)">
            <span className="material-symbols-outlined" aria-hidden="true">image_search</span>
          </button>
          <button type="submit" className="btn btn--primary" disabled={loading || !query.trim()} aria-busy={loading}>
            {loading ? <span className="material-symbols-outlined spin" aria-hidden="true">progress_activity</span> : null}
            Search
          </button>
        </form>

        <div className="search-filters">
          <div className="search-types" role="group" aria-label="Kind of file">
            {TYPE_FILTERS.map((f) => (
              <button
                key={f.label}
                type="button"
                aria-pressed={type === f.value}
                className="search-type"
                onClick={() => pickType(f.value)}
              >
                {f.label}
              </button>
            ))}
          </div>
          <div className="search-views" role="group" aria-label="Show results as">
            <button type="button" className="search-type" aria-pressed={view === 'moments'} onClick={() => pickView('moments')}>Moments</button>
            <button type="button" className="search-type" aria-pressed={view === 'timeline'} onClick={() => pickView('timeline')}>Across the course</button>
          </div>
          {folders?.length > 1 && (
            <select
              className="search-course"
              value={course}
              onChange={(e) => pickCourse(e.target.value)}
              aria-label="Course"
            >
              <option value="">All courses</option>
              {folders.map((f) => <option key={f.folder} value={f.folder}>{f.name}</option>)}
            </select>
          )}
        </div>

        <div className="search-body">
          {error && (
            <div className="notice notice--error" role="alert">
              <span className="material-symbols-outlined" aria-hidden="true">error</span>{error}
            </div>
          )}

          {loading && !results && (
            <ul className="hits" aria-hidden="true">
              {[0, 1, 2, 3].map((i) => (
                <li key={i} className="hit hit--skeleton">
                  <span className="skeleton" style={{ width: '3.5em' }} />
                  <span className="hit-text">
                    <span className="skeleton" style={{ width: '45%' }} />
                    <span className="skeleton" style={{ width: '90%' }} />
                    <span className="skeleton" style={{ width: '70%' }} />
                  </span>
                </li>
              ))}
            </ul>
          )}

          {!results && !timeline && !error && !loading && (libraryEmpty ? (
            <div className="empty">
              <h2>Add your first course</h2>
              <p>Point TOBU at a folder of lecture recordings, slides and notes. It transcribes and indexes them on this computer, so you can search what was said.</p>
              <Link to="/library" className="btn btn--primary">Go to Library</Link>
            </div>
          ) : (
            <div className="empty">
              <h2>Ask it the way you’d ask a classmate</h2>
              <p>TOBU searches by meaning and jumps to the moment in the lecture or the page in the slides.</p>
              <div className="search-examples">
                {examplesFrom(folders).map((q) => (
                  <button key={q} type="button" className="link" onClick={() => tryExample(q)}>{q}</button>
                ))}
              </div>
            </div>
          ))}

          {timeline && (
            <Timeline
              files={timeline}
              query={lastQuery}
              onOpen={(hit) => { setTrail([]); setOpened(hit); }}
              openKey={opened ? `${opened.file_path}-${opened.start}` : null}
            />
          )}

          {results && results.length === 0 && imageQuery && (
            <div className="empty">
              <h2>Nothing in your lectures looks like that picture</h2>
              <p>Picture search matches frames from lecture videos and slide pages. Try a screenshot of a slide.</p>
            </div>
          )}

          {results && results.length === 0 && !imageQuery && (
            <div className="empty">
              <h2>Nothing found for “{lastQuery}”</h2>
              <p>Try other words, or clear the filters.{stats.pending.length ? ' Some files are still being indexed.' : ''}</p>
            </div>
          )}

          {onlyLoose && !showWeak && (
            <div className="empty">
              <h2>Nothing close to “{lastQuery}”</h2>
              <p>Your library doesn’t seem to cover this. Try other words, or clear the filters.{stats.pending.length ? ' Some files are still being indexed.' : ''}</p>
              <button type="button" className="link" onClick={() => setShowWeak(true)}>
                Show the {weak.length} nearest passage{weak.length === 1 ? '' : 's'} anyway
              </button>
            </div>
          )}

          {results && results.length > 0 && (!onlyLoose || showWeak) && (
            <>
              <div className="hits-head">
                <span>Where</span>
                <span>
                  {onlyLoose ? 'Loose matches' : <><span className="num">{count}</span> result{count === 1 ? '' : 's'}</>}
                  {imageQuery ? ` like ${imageQuery}` : ` for “${lastQuery}”`}
                </span>
              </div>
              <ul className="hits stagger" role="listbox" aria-label="Results" key={`${lastQuery}|${imageQuery}|${type}|${course}`}>
                {shown.map((item, i) => {
                  const t = typeOf(item);
                  const course = folderName(item.file_path);
                  return (
                    <li key={`${item.file_path}-${item.start}-${i}`} style={{ '--i': i }}>
                      <button
                        type="button"
                        role="option"
                        aria-selected={!opened && selected === i}
                        className={`hit ${!imageQuery && weak.includes(item) ? 'hit--weak' : ''}`}
                        onClick={() => select(i)}
                      >
                        <span className="hit-where"><Locator item={item} /></span>
                        <span className="hit-text">
                          <span className="hit-title">{item.file_name || baseName(item.file_path)}</span>
                          {(item.passage || item.text) && (
                            <span className="hit-snippet"><Highlight text={item.passage || item.text} query={lastQuery} /></span>
                          )}
                          {!item.text && item.thumbnail && (
                            <img className="hit-frame" src={`${API_BASE}/media/thumbnail?path=${encodeURIComponent(item.thumbnail)}`} alt="" loading="lazy" />
                          )}
                          <span className="hit-meta">
                            <span>{item.match_kind === 'shown' ? 'On screen' : item.also_shown ? `${TYPE_META[t].label}, also on screen` : TYPE_META[t].label}</span>
                            {course && <span>{course}{item.also_in?.length ? `, also in ${item.also_in.join(', ')}` : ''}</span>}
                            {item.missing && <span className="hit-missing">File moved or deleted</span>}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
              {!showWeak && strong.length > 0 && weak.length > 0 && (
                <button type="button" className="link search-more" onClick={() => setShowWeak(true)}>
                  Show {weak.length} weaker match{weak.length === 1 ? '' : 'es'}
                </button>
              )}
            </>
          )}
        </div>
      </section>

      <aside className="search-sheet" aria-label="Preview">
        {current ? (
          <Preview
            key={`${current.file_path}-${current.start}-${current.resume_at ?? ''}`}
            item={current}
            back={trail[trail.length - 1] || null}
            onBack={goBack}
            onClose={closePreview}
            onOpen={openFrom}
          />
        ) : (
          <div className="sheet-idle">
            {/* One panda per screen: on Search it lives here */}
            <Mascot size="lg" mood="peek" />
            <p>Pick a result. Lectures play from the matched moment; slides open on the matched page. You can also paste a screenshot into the search box.</p>
          </div>
        )}
      </aside>
    </div>
  );
}
