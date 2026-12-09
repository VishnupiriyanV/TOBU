import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useOutletContext, useSearchParams } from 'react-router-dom';
import { searchHybrid } from '../api';
import { TYPE_META, typeOf, baseName, folderName, formatTimestamp } from '../lib/format';
import Preview from '../components/Preview';
import './SearchPage.css';

const TYPE_FILTERS = [
  { value: null, label: 'Everything' },
  { value: 'video', label: 'Lectures' },
  { value: 'pdf', label: 'Slides' },
  { value: 'note', label: 'Notes' },
];

// RRF scores below this only appeared low in one ranking: shown on request.
const STRONG_MATCH = 0.01;

const EXAMPLES = [
  'where was backpropagation explained?',
  'definition of entropy',
  'what is on the exam',
];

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
  if (t === 'video' && item.start != null) return <span className="num">{formatTimestamp(Number(item.start))}</span>;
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
  const inputRef = useRef(null);

  // Searches are linkable: #/?q=entropy&type=pdf runs on load
  useEffect(() => {
    const q = params.get('q');
    if (q) { setQuery(q); runSearch(q); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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

  const runSearch = async (q = query, t = type, c = course) => {
    if (!q.trim()) return;
    setLoading(true);
    setError(null);
    setSelected(null);
    setShowWeak(false);
    try {
      const data = await searchHybrid({
        query: q.trim(),
        limit: 30,
        source_types: t ? [t] : null,
        folders: c ? [c] : null,
      });
      setResults(data.items || []);
      setLastQuery(q.trim());
      const next = { q: q.trim() };
      if (t) next.type = t;
      if (c) next.course = c;
      setParams(next, { replace: true });
    } catch (err) {
      setResults(null);
      setError(
        err.response
          ? err.response.data?.error?.message || 'Search failed. Check that the AI models are downloaded.'
          : 'TOBU’s engine is not running. Start the backend, then search again.'
      );
    } finally {
      setLoading(false);
    }
  };

  const pickType = (t) => { setType(t); if (lastQuery) runSearch(lastQuery, t, course); };
  const pickCourse = (c) => { setCourse(c); if (lastQuery) runSearch(lastQuery, type, c); };
  const tryExample = (q) => { setQuery(q); runSearch(q); };

  const { strong, weak } = useMemo(() => {
    const all = results || [];
    return {
      strong: all.filter((r) => r.score >= STRONG_MATCH),
      weak: all.filter((r) => r.score < STRONG_MATCH),
    };
  }, [results]);
  const shown = showWeak || strong.length === 0 ? [...strong, ...weak] : strong;
  const libraryEmpty = folders && stats.total === 0;
  const count = strong.length || (results?.length ?? 0);

  // Arrow keys move through results
  const onListKey = (e) => {
    if (!shown.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const dir = e.key === 'ArrowDown' ? 1 : -1;
      const next = Math.max(0, Math.min(shown.length - 1, (selected ?? -1) + dir));
      setSelected(next);
      // Keep keyboard focus on the highlighted row
      e.currentTarget.querySelectorAll('.hit')[next]?.focus();
    }
  };

  const current = selected != null ? shown[selected] : null;

  return (
    <div className="search">
      <section className="search-index" onKeyDown={onListKey} aria-label="Search">
        <form className="search-form" onSubmit={(e) => { e.preventDefault(); runSearch(); }}>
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
            placeholder="Ask your lectures, slides and notes"
          />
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

          {!results && !error && !loading && (libraryEmpty ? (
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
                {EXAMPLES.map((q) => (
                  <button key={q} type="button" className="link" onClick={() => tryExample(q)}>{q}</button>
                ))}
              </div>
            </div>
          ))}

          {results && results.length === 0 && (
            <div className="empty">
              <h2>Nothing found for “{lastQuery}”</h2>
              <p>Try other words, or clear the filters.{stats.pending.length ? ' Some files are still being indexed.' : ''}</p>
            </div>
          )}

          {results && results.length > 0 && (
            <>
              <div className="hits-head">
                <span>Where</span>
                <span><span className="num">{count}</span> result{count === 1 ? '' : 's'} for “{lastQuery}”</span>
              </div>
              <ul className="hits" role="listbox" aria-label="Results">
                {shown.map((item, i) => {
                  const t = typeOf(item);
                  const course = folderName(item.file_path);
                  return (
                    <li key={`${item.file_path}-${item.start}-${i}`}>
                      <button
                        type="button"
                        role="option"
                        aria-selected={selected === i}
                        className={`hit ${item.score < STRONG_MATCH ? 'hit--weak' : ''}`}
                        onClick={() => setSelected(i)}
                      >
                        <span className="hit-where"><Locator item={item} /></span>
                        <span className="hit-text">
                          <span className="hit-title">{item.file_name || baseName(item.file_path)}</span>
                          {item.text && (
                            <span className="hit-snippet"><Highlight text={item.text} query={lastQuery} /></span>
                          )}
                          <span className="hit-meta">
                            <span>{TYPE_META[t].label}</span>
                            {course && <span>{course}</span>}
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
            key={`${current.file_path}-${current.start}`}
            item={current}
            onClose={() => setSelected(null)}
          />
        ) : (
          <div className="sheet-idle">
            <p>Pick a result. Lectures play from the matched moment; slides open on the matched page.</p>
          </div>
        )}
      </aside>
    </div>
  );
}
