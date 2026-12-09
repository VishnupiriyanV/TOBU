import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useOutletContext, useSearchParams } from 'react-router-dom';
import { searchHybrid } from '../api';
import { TYPE_META, typeOf, baseName, folderName, locationLabel } from '../lib/format';
import Preview from '../components/Preview';
import './SearchPage.css';

const TYPE_FILTERS = [
  { value: null, label: 'Everything' },
  { value: 'video', label: 'Lectures', icon: TYPE_META.video.icon },
  { value: 'pdf', label: 'Slides', icon: TYPE_META.pdf.icon },
  { value: 'note', label: 'Notes', icon: TYPE_META.note.icon },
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

export default function SearchPage() {
  const { folders, stats } = useOutletContext();
  const [query, setQuery] = useState('');
  const [lastQuery, setLastQuery] = useState('');
  const [type, setType] = useState(null);
  const [course, setCourse] = useState('');
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState(null);
  const [showWeak, setShowWeak] = useState(false);
  const inputRef = useRef(null);
  const [params, setParams] = useSearchParams();

  // Searches are linkable: #/?q=entropy runs on load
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
      setParams({ q: q.trim() }, { replace: true });
    } catch (err) {
      setResults(null);
      setError(
        err.response
          ? err.response.data?.error?.message || 'Search failed. Check that the AI models are downloaded.'
          : "Can't reach the TOBU engine. Is the backend running?"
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

  // Arrow keys move through results
  const onListKey = (e) => {
    if (!shown.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const dir = e.key === 'ArrowDown' ? 1 : -1;
      setSelected((s) => Math.max(0, Math.min(shown.length - 1, (s ?? -1) + dir)));
    }
  };

  return (
    <div className="search-page">
      <section className="search-main" onKeyDown={onListKey}>
        <form
          className="search-bar"
          onSubmit={(e) => { e.preventDefault(); runSearch(); }}
        >
          <span className="material-symbols-outlined">search</span>
          <input
            ref={inputRef}
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask your lectures, slides and notes…"
            aria-label="Search"
          />
          {loading
            ? <span className="material-symbols-outlined spin">progress_activity</span>
            : <kbd>Enter</kbd>}
        </form>

        <div className="search-filters">
          {TYPE_FILTERS.map((f) => (
            <button
              key={f.label}
              className={`chip ${type === f.value ? 'chip--active' : ''}`}
              onClick={() => pickType(f.value)}
            >
              {f.icon && <span className="material-symbols-outlined">{f.icon}</span>}
              {f.label}
            </button>
          ))}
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

        <div className="search-results" role="listbox" tabIndex={-1}>
          {error && (
            <div className="error-banner">
              <span className="material-symbols-outlined">error</span>{error}
            </div>
          )}

          {!results && !error && (libraryEmpty ? (
            <div className="empty">
              <span className="material-symbols-outlined">school</span>
              <h2>Add your first course</h2>
              <p>Point TOBU at a folder of lecture recordings, slides and notes. It transcribes and indexes everything on this computer, so you can search what was said.</p>
              <Link to="/library" className="btn btn--primary">Go to Library</Link>
            </div>
          ) : (
            <div className="empty">
              <span className="material-symbols-outlined">manage_search</span>
              <h2>Search by meaning, not just keywords</h2>
              <p>Ask a question the way you'd ask a classmate. TOBU jumps to the moment in the lecture or the page in the slides.</p>
              <div className="search-examples">
                {EXAMPLES.map((q) => (
                  <button key={q} className="chip" onClick={() => tryExample(q)}>{q}</button>
                ))}
              </div>
            </div>
          ))}

          {results && results.length === 0 && (
            <div className="empty">
              <span className="material-symbols-outlined">search_off</span>
              <h2>Nothing found for “{lastQuery}”</h2>
              <p>Try different words, or remove the filters.{stats.pending.length ? ' Some files are still being indexed.' : ''}</p>
            </div>
          )}

          {results && results.length > 0 && (
            <p className="search-count">
              {strong.length || results.length} result{(strong.length || results.length) === 1 ? '' : 's'} for “{lastQuery}”
            </p>
          )}

          {shown.map((item, i) => {
            const t = typeOf(item);
            const meta = TYPE_META[t];
            const loc = locationLabel(item);
            const course = folderName(item.file_path);
            return (
              <button
                key={`${item.file_path}-${item.start}-${i}`}
                role="option"
                aria-selected={selected === i}
                className={`result ${selected === i ? 'result--active' : ''} ${item.score < STRONG_MATCH ? 'result--weak' : ''}`}
                onClick={() => setSelected(i)}
              >
                <span className={`material-symbols-outlined result-icon ${meta.className}`}>{meta.icon}</span>
                <span className="result-body">
                  <span className="result-head">
                    <span className="result-title">{item.file_name || baseName(item.file_path)}</span>
                    {loc && <span className="result-loc">{loc}</span>}
                  </span>
                  {item.text && (
                    <span className="result-snippet"><Highlight text={item.text} query={lastQuery} /></span>
                  )}
                  <span className="result-meta">
                    {meta.label}{course && ` · ${course}`}
                  </span>
                </span>
              </button>
            );
          })}

          {!showWeak && strong.length > 0 && weak.length > 0 && (
            <button className="btn btn--ghost search-more" onClick={() => setShowWeak(true)}>
              <span className="material-symbols-outlined">expand_more</span>
              Show {weak.length} weaker match{weak.length === 1 ? '' : 'es'}
            </button>
          )}
        </div>
      </section>

      <aside className={`search-preview ${selected != null && shown[selected] ? 'search-preview--open' : ''}`}>
        {selected != null && shown[selected] ? (
          <Preview
            key={`${shown[selected].file_path}-${shown[selected].start}`}
            item={shown[selected]}
            onClose={() => setSelected(null)}
          />
        ) : (
          <div className="empty">
            <span className="material-symbols-outlined">play_circle</span>
            <p>Pick a result to play the lecture from that moment or open the slide.</p>
          </div>
        )}
      </aside>
    </div>
  );
}
