import { useEffect, useState } from 'react';
import { API_BASE, browseFolder, ingestFolder, setOnboardingCompleted } from '../api';
import './Onboarding.css';

const MODELS = [
  { key: 'semantic', label: 'Search model', note: 'understands your questions' },
  { key: 'visual', label: 'Vision model', note: 'understands video frames' },
  { key: 'summarizer', label: 'Summary model', note: 'summarises each file' },
];

export default function Onboarding({ onComplete }) {
  const [step, setStep] = useState(1);
  const [models, setModels] = useState({});
  const [downloading, setDownloading] = useState(false);
  const [folder, setFolder] = useState('');
  const [error, setError] = useState(null);

  useEffect(() => {
    let alive = true;
    const poll = () =>
      fetch(`${API_BASE}/system/models/status`)
        .then((r) => r.json())
        .then((d) => { if (alive && d.ok) setModels(d.data); })
        .catch(() => {});
    const first = setTimeout(poll, 0);
    const id = setInterval(poll, 3000);
    return () => { alive = false; clearTimeout(first); clearInterval(id); };
  }, []);

  const allReady = MODELS.every((m) => models[m.key]);

  const download = async () => {
    setDownloading(true);
    await fetch(`${API_BASE}/system/models/download`, { method: 'POST' }).catch(() => setDownloading(false));
  };

  const pickFolder = async () => {
    const { path } = await browseFolder().catch(() => ({}));
    if (path) setFolder(path);
  };

  const finish = async () => {
    setError(null);
    try {
      if (folder) await ingestFolder(folder, true);
      await setOnboardingCompleted();
      onComplete();
    } catch (err) {
      setError(err.response?.data?.error?.message || err.message);
    }
  };

  return (
    <div className="onb-overlay">
      <div className="onb-card">
        <div className="onb-steps">
          {[1, 2, 3].map((n) => <span key={n} className={n <= step ? 'on' : ''} />)}
        </div>

        {step === 1 && (
          <>
            <h1>Find anything your lecturer said</h1>
            <p>TOBU turns your lecture recordings, slides and notes into one searchable library. Ask a question and jump straight to the moment in the video or the page in the slides.</p>
            <ul className="onb-points">
              <li><span className="material-symbols-outlined">smart_display</span>Transcribes lectures and links every sentence to its timestamp</li>
              <li><span className="material-symbols-outlined">manage_search</span>Searches by meaning, so you don't need the exact words</li>
              <li><span className="material-symbols-outlined">lock</span>Runs on this computer. Nothing is uploaded.</li>
            </ul>
            <button className="btn btn--primary onb-next" onClick={() => setStep(2)}>Get started</button>
          </>
        )}

        {step === 2 && (
          <>
            <h1>Download the AI models</h1>
            <p>One-time download of about 1.5 GB. After that TOBU works fully offline.</p>
            <ul className="onb-models">
              {MODELS.map((m) => (
                <li key={m.key}>
                  <span className={`material-symbols-outlined ${models[m.key] ? 'ok' : ''}`}>
                    {models[m.key] ? 'check_circle' : downloading ? 'downloading' : 'radio_button_unchecked'}
                  </span>
                  <span>{m.label} <small>{m.note}</small></span>
                </li>
              ))}
            </ul>
            {allReady ? (
              <button className="btn btn--primary onb-next" onClick={() => setStep(3)}>Continue</button>
            ) : (
              <button className="btn btn--primary onb-next" onClick={download} disabled={downloading}>
                {downloading ? 'Downloading… this can take a few minutes' : 'Download models'}
              </button>
            )}
          </>
        )}

        {step === 3 && (
          <>
            <h1>Add your first course</h1>
            <p>Pick a folder with one course's lecture videos, slides and notes. You can add more courses later from the Library.</p>
            <button className="onb-folder" onClick={pickFolder}>
              <span className="material-symbols-outlined">folder_open</span>
              {folder || 'Choose a folder…'}
            </button>
            {error && <div className="error-banner">{error}</div>}
            <div className="onb-row">
              <button className="btn btn--ghost" onClick={finish}>Skip for now</button>
              <button className="btn btn--primary" onClick={finish} disabled={!folder}>Start indexing</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
