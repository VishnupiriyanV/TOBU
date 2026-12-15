import { TYPE_META, typeOf, formatTimestamp, isTimed } from '../lib/format';
import './Timeline.css';

// A topic followed across the course: one row per lecture or slide deck, in course order,
// each mention marked where it falls in the file.
export default function Timeline({ files, query, onOpen, openKey }) {
  if (!files.length) {
    return (
      <div className="empty">
        <h2>“{query}” doesn’t come up in this course</h2>
        <p>Try a broader word, or switch back to Moments to see looser matches.</p>
      </div>
    );
  }
  const mentions = files.reduce((n, f) => n + f.hits.length, 0);

  return (
    <section className="tl" aria-label={`Where “${query}” comes up`}>
      <p className="tl-sum">
        “{query}” comes up <span className="num">{mentions}</span> time{mentions === 1 ? '' : 's'} in{' '}
        <span className="num">{files.length}</span> file{files.length === 1 ? '' : 's'}, in course order.
      </p>
      <ol className="tl-rows">
        {files.map((f) => {
          const t = typeOf(f);
          const timed = isTimed(t);
          const end = Math.max(f.duration || 0, ...f.hits.map((h) => Number(h.end || h.start || 0))) || 1;
          return (
            <li key={f.file_path} className="tl-row">
              <div className="tl-name">
                <span className="tl-title">{f.file_name}</span>
                <span className="tl-meta">{TYPE_META[t].label}{f.course ? `, ${f.course}` : ''}</span>
              </div>
              {timed ? (
                <div className="tl-track" role="group" aria-label={`${f.file_name}, ${formatTimestamp(end)} long`}>
                  {f.hits.map((h) => {
                    const key = `${f.file_path}-${h.start}`;
                    return (
                      <button
                        key={key}
                        type="button"
                        className={`tl-mark ${h.match_kind === 'shown' ? 'is-shown' : ''}`}
                        style={{ left: `${(100 * Number(h.start || 0)) / end}%` }}
                        aria-pressed={openKey === key}
                        aria-label={`${formatTimestamp(h.start)}${h.match_kind === 'shown' ? ', on screen' : ''}: ${h.text || ''}`}
                        title={`${formatTimestamp(h.start)}  ${h.text || 'on screen'}`}
                        onClick={() => onOpen(h)}
                      />
                    );
                  })}
                  <span className="tl-end num">{formatTimestamp(end)}</span>
                </div>
              ) : (
                <div className="tl-pages">
                  {f.hits.map((h) => (
                    <button key={`${h.start}-${h.text?.slice(0, 20)}`} type="button" className="link" onClick={() => onOpen(h)}>
                      {t === 'pdf' ? <>p. <span className="num">{h.start}</span></> : 'open'}
                    </button>
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
