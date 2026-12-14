import { useEffect, useRef, useState } from 'react';
import { getSettings, ingestUrl, saveSettings, uploadRecording } from '../api';
import api from '../api';
import { formatTimestamp } from '../lib/format';
import './LibraryTools.css';

function CoursePicker({ folders, value, onChange, id }) {
  return (
    <select id={id} className="lt-course" value={value} onChange={(e) => onChange(e.target.value)} required>
      <option value="" disabled>Choose a course</option>
      {folders.map((f) => <option key={f.folder} value={f.folder}>{f.name}</option>)}
    </select>
  );
}

// Paste a YouTube (or Panopto, Vimeo…) link: TOBU downloads it into a course folder and indexes it.
export function AddFromLink({ folders, onDone, onClose }) {
  const [url, setUrl] = useState('');
  const [course, setCourse] = useState(folders[0]?.folder || '');
  const [error, setError] = useState(null);
  const [downloads, setDownloads] = useState([]);

  useEffect(() => {
    let alive = true;
    const poll = () => api.get('/ingest/downloads').then((r) => {
      if (!alive) return;
      const list = r.data.data.downloads || [];
      setDownloads(list);
      if (list.some((d) => d.state === 'done')) onDone?.();
    }).catch(() => {});
    poll();
    const id = setInterval(poll, 1500);
    return () => { alive = false; clearInterval(id); };
  }, [onDone]);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    try {
      await ingestUrl(url.trim(), course);
      setUrl('');
    } catch (err) {
      setError(err.response?.data?.error?.message || err.message);
    }
  };

  return (
    <section className="lt-panel" aria-label="Add a lecture from a link">
      <form className="lt-row" onSubmit={submit}>
        <label htmlFor="lt-url" className="visually-hidden">Lecture link</label>
        <input
          id="lt-url"
          className="lt-input"
          type="url"
          placeholder="https://www.youtube.com/watch?v=…"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          required
          autoFocus
        />
        <label htmlFor="lt-url-course" className="visually-hidden">Save into course</label>
        <CoursePicker id="lt-url-course" folders={folders} value={course} onChange={setCourse} />
        <button type="submit" className="btn btn--primary" disabled={!url.trim() || !course}>Download</button>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
          <span className="material-symbols-outlined" aria-hidden="true">close</span>
        </button>
      </form>
      <p className="lt-note">Works with YouTube, Vimeo, public Panopto and most video sites. A lecture behind a sign-in has to be downloaded from the site first.</p>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {downloads.length > 0 && (
        <ul className="lt-downloads">
          {downloads.map((d) => (
            <li key={d.id}>
              <span className="lt-dl-name">{d.title || d.url}</span>
              {d.state === 'downloading' && (
                <span className="state state--busy">
                  <span className="state-track" aria-hidden="true"><span style={{ transform: `scaleX(${d.progress || 0})` }} /></span>
                  <span>Downloading</span>
                  <span className="num">{Math.round((d.progress || 0) * 100)}%</span>
                </span>
              )}
              {d.state === 'done' && <span className="state state--ok">Downloaded, now indexing</span>}
              {d.state === 'failed' && <span className="state state--err">{d.error}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// Record a lecture live (microphone), saved into a course folder and indexed when it stops.
export function Recorder({ folders, onDone, onClose }) {
  const [course, setCourse] = useState(folders[0]?.folder || '');
  const [state, setState] = useState('idle'); // idle, recording, saving
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState(null);
  const rec = useRef(null);

  useEffect(() => {
    if (state !== 'recording') return undefined;
    const startedAt = Date.now() - elapsed * 1000;
    const id = setInterval(() => setElapsed((Date.now() - startedAt) / 1000), 500);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state]);

  // Stop the microphone if the panel closes mid-recording
  useEffect(() => () => rec.current?.stream?.getTracks().forEach((t) => t.stop()), []);

  const start = async () => {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream, { mimeType: MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : undefined });
      const chunks = [];
      recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setState('saving');
        try {
          await uploadRecording(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }), course, 'recording.webm');
          setState('idle');
          setElapsed(0);
          onDone?.('Recording saved. TOBU is transcribing it now.');
        } catch (err) {
          setState('idle');
          setError(err.response?.data?.error?.message || 'The recording could not be saved.');
        }
      };
      recorder.start(10_000);
      rec.current = { recorder, stream };
      setElapsed(0);
      setState('recording');
    } catch {
      setError('TOBU can’t use the microphone. Allow microphone access for TOBU and try again.');
    }
  };

  const stop = () => rec.current?.recorder.state === 'recording' && rec.current.recorder.stop();

  return (
    <section className="lt-panel" aria-label="Record a lecture">
      <div className="lt-row">
        <label htmlFor="lt-rec-course" className="visually-hidden">Save into course</label>
        <CoursePicker id="lt-rec-course" folders={folders} value={course} onChange={setCourse} />
        {state === 'recording' ? (
          <button type="button" className="btn btn--danger" onClick={stop}>
            <span className="material-symbols-outlined" aria-hidden="true">stop</span>
            Stop and save <span className="num">{formatTimestamp(elapsed)}</span>
          </button>
        ) : (
          <button type="button" className="btn btn--primary" onClick={start} disabled={!course || state === 'saving'}>
            <span className="material-symbols-outlined" aria-hidden="true">mic</span>
            {state === 'saving' ? 'Saving…' : 'Start recording'}
          </button>
        )}
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close" disabled={state !== 'idle'}>
          <span className="material-symbols-outlined" aria-hidden="true">close</span>
        </button>
      </div>
      {state === 'recording' && <p className="lt-note" role="status">Recording. Keep TOBU open until you stop.</p>}
      {state === 'idle' && <p className="lt-note">Records from this computer’s microphone. The recording is saved into the course folder and searchable once it’s transcribed.</p>}
      {error && <div className="notice notice--error" role="alert">{error}</div>}
    </section>
  );
}

// Fast or best transcription, and which languages search understands
export function SpeechSetting() {
  const [s, setS] = useState(null);
  const [error, setError] = useState(null);
  const load = () => getSettings().then((d) => { setS(d); setError(null); })
    .catch(() => setError('Settings can’t be loaded: TOBU’s engine is not running.'));
  useEffect(() => { load(); }, []);
  const save = (patch) => saveSettings(patch)
    .then((d) => { setS(d); setError(null); })
    .catch((err) => setError(err.response?.data?.error?.message || 'That setting could not be saved. Try again.'));
  if (!s) {
    return error
      ? <div className="notice notice--error" role="alert">{error} <button type="button" className="link" onClick={load}>Try again</button></div>
      : null;
  }
  const auto = s.gpu ? 'best' : 'fast';
  return (
    <section className="lt-setting" aria-labelledby="lt-speech">
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      <h2 id="lt-speech">Transcription</h2>
      <div className="lt-choices" role="radiogroup" aria-labelledby="lt-speech">
        {[
          ['auto', `Automatic (${auto === 'best' ? 'best' : 'fast'} on this computer)`],
          ['fast', 'Fast: several times quicker on a laptop'],
          ['best', 'Best: most accurate, needs a graphics card to be quick'],
        ].map(([v, label]) => (
          <label key={v} className="lt-choice">
            <input type="radio" name="speech" value={v} checked={s.transcription_quality === v} onChange={() => save({ transcription_quality: v })} />
            {label}
          </label>
        ))}
      </div>
      <p className="lt-note">Applies to files indexed from now on. A different speech model downloads once if needed.</p>
      <h2 id="lt-language">Search language</h2>
      <div className="lt-choices" role="radiogroup" aria-labelledby="lt-language">
        {[
          ['english', 'English: best for English lectures'],
          ['multilingual', 'Any language: for lectures, or questions, in any of 50+ languages'],
        ].map(([v, label]) => (
          <label key={v} className="lt-choice">
            <input type="radio" name="language" value={v} checked={(s.search_language || 'english') === v} onChange={() => save({ search_language: v })} />
            {label}
          </label>
        ))}
      </div>
      <p className="lt-note" role="status">
        {s.search_language_ready === false
          ? 'Switching: the search model downloads once (about 480 MB), then your library is updated. Search keeps working meanwhile.'
          : 'Changing this updates your whole library. Nothing is transcribed again.'}
      </p>
    </section>
  );
}
