import { useEffect, useMemo, useRef, useState } from 'react';
import { getTranscript } from '../api';
import { formatTimestamp } from '../lib/format';
import './Transcript.css';

// The whole lecture as text: chapters, the sentence being said highlighted,
// click any line to jump the player there.
export default function Transcript({ filePath, time, onSeek }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [follow, setFollow] = useState(true);
  const listRef = useRef(null);

  useEffect(() => {
    let alive = true;
    getTranscript(filePath)
      .then((d) => alive && setData(d))
      .catch((err) => alive && setError(err.response?.data?.error?.message || 'The transcript could not be loaded.'));
    return () => { alive = false; };
  }, [filePath]);

  const segments = useMemo(() => data?.segments || [], [data]);
  const chapters = useMemo(() => data?.chapters || [], [data]);

  // Index of the segment being said at `time`
  const current = useMemo(() => {
    if (time == null || !segments.length) return -1;
    let lo = 0, hi = segments.length - 1, found = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (segments[mid].start <= time) { found = mid; lo = mid + 1; } else hi = mid - 1;
    }
    return found;
  }, [segments, time]);

  useEffect(() => {
    if (!follow || current < 0) return;
    const list = listRef.current;
    const row = list?.querySelector(`[data-i="${current}"]`);
    if (!row) return;
    // Scroll the transcript list only: scrollIntoView would also move the whole preview
    // and pull the buttons away from the cursor while the lecture plays.
    const top = row.offsetTop - list.offsetTop;
    if (top < list.scrollTop || top + row.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = top - list.clientHeight / 3;
    }
  }, [current, follow]);

  if (error) return <p className="ts-msg">{error}</p>;
  if (!data) return <p className="ts-msg">Loading transcript…</p>;
  if (!segments.length) return <p className="ts-msg">This recording has no speech TOBU could transcribe.</p>;

  // Chapter heading before the first segment at or after each chapter start
  const headingAt = new Map();
  chapters.forEach((c) => {
    const i = segments.findIndex((s) => s.start >= c.start - 0.5);
    if (i >= 0 && !headingAt.has(i)) headingAt.set(i, c);
  });

  return (
    <section className="ts" aria-label="Transcript">
      <div className="ts-head">
        <h3>Transcript</h3>
        <label className="ts-follow">
          <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          Follow along
        </label>
      </div>

      {chapters.length > 1 && (
        <nav className="ts-chapters" aria-label="Chapters">
          <ol>
            {chapters.map((c) => (
              <li key={c.start}>
                <button type="button" onClick={() => onSeek(c.start)}>
                  <span className="num">{formatTimestamp(c.start)}</span>
                  <span>{c.title}</span>
                </button>
              </li>
            ))}
          </ol>
        </nav>
      )}

      <ol className="ts-lines" ref={listRef}>
        {segments.map((s, i) => (
          <li key={`${s.start}-${i}`} data-i={i}>
            {headingAt.has(i) && chapters.length > 1 && <p className="ts-chapter">{headingAt.get(i).title}</p>}
            <button
              type="button"
              className="ts-line"
              aria-current={i === current ? 'true' : undefined}
              onClick={() => onSeek(s.start)}
            >
              <span className="num">{formatTimestamp(s.start)}</span>
              <span>{s.text}</span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
