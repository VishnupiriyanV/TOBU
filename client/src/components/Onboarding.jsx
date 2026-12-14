import { useEffect, useState } from 'react';
import {
  downloadModels, getModelStatus, getSampleStatus, ingestFolder, installSample, pickFolder, setOnboardingCompleted,
} from '../api';
import { formatBytes } from '../lib/format';
import useDropFolder from '../lib/useDropFolder';
import Mascot from './Mascot';
import './Onboarding.css';

const NOTES = {
  semantic: 'understands your questions',
  visual: 'understands what is on screen',
  summarizer: 'summarises each file',
  whisper_best: 'turns speech into text, tuned for your graphics card',
  whisper_fast: 'turns speech into text, sized for a laptop',
};

export default function Onboarding({ onComplete }) {
  const [step, setStep] = useState(1);
  const [status, setStatus] = useState(null);
  const [folder, setFolder] = useState('');
  const [sample, setSample] = useState(null);
  const [error, setError] = useState(null);
  const dropProps = useDropFolder(setFolder);

  useEffect(() => {
    let alive = true;
    const poll = () => getModelStatus().then((d) => alive && setStatus(d)).catch(() => {});
    const first = setTimeout(poll, 0);
    const id = setInterval(poll, 1500);
    return () => { alive = false; clearTimeout(first); clearInterval(id); };
  }, []);

  useEffect(() => {
    if (sample?.state !== 'downloading') return undefined;
    const id = setInterval(() => getSampleStatus().then(setSample).catch(() => {}), 1500);
    return () => clearInterval(id);
  }, [sample?.state]);

  const models = Object.entries(status?.models || {});
  const total = models.reduce((n, [, m]) => n + m.total, 0);
  const done = models.reduce((n, [, m]) => n + m.bytes, 0);
  const downloading = Boolean(status?.downloading);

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

  const trySample = async () => {
    setError(null);
    try {
      setSample(await installSample());
    } catch (err) {
      setError(err.response?.data?.error?.message || err.message);
    }
  };

  useEffect(() => {
    if (sample?.state === 'ready') {
      setOnboardingCompleted().then(onComplete).catch(() => {});
    }
  }, [sample?.state, onComplete]);

  return (
    <div className="onb-overlay">
      <div className="onb-card">
        <p className="onb-step">Step <span className="num">{step}</span> of <span className="num">3</span></p>

        {step === 1 && (
          <>
            <Mascot size="lg" mood="wave" className="onb-mascot" />
            <h1>Find anything your lecturer said</h1>
            <p>TOBU turns your lecture recordings, slides and notes into one searchable library. Ask a question and jump straight to the moment in the video or the page in the slides.</p>
            <ul className="onb-points">
              <li>Transcribes lectures and links every sentence to its timestamp</li>
              <li>Reads what was on screen and links each slide to when it was shown</li>
              <li>Runs on this computer. Nothing is uploaded.</li>
            </ul>
            <button type="button" className="btn btn--primary onb-next" onClick={() => setStep(2)}>Get started</button>
          </>
        )}

        {step === 2 && (
          <>
            <h1>Download the AI models</h1>
            <p>
              One-time download of <span className="num">{formatBytes(total)}</span>, chosen for this computer.
              After that TOBU works fully offline.
            </p>
            <ul className="onb-models">
              {models.map(([key, m]) => (
                <li key={key}>
                  <span className={`material-symbols-outlined ${m.ready ? 'ok' : ''}`} aria-hidden="true">
                    {m.ready ? 'check_circle' : status?.current === key ? 'downloading' : 'radio_button_unchecked'}
                  </span>
                  <span className="onb-model">{m.label}<small>{NOTES[key]}</small></span>
                  <span className="onb-model-state">
                    {m.ready ? 'Ready' : status?.current === key
                      ? <span className="num">{formatBytes(m.bytes)} of {formatBytes(m.total)}</span>
                      : downloading ? 'Waiting' : <span className="num">{formatBytes(m.total)}</span>}
                  </span>
                  {status?.current === key && (
                    <span className="tail-track onb-track" aria-hidden="true">
                      <span className="tail" style={{ width: `${Math.max(2, (m.total ? m.bytes / m.total : 0) * 100)}%` }} />
                    </span>
                  )}
                </li>
              ))}
            </ul>
            {status?.error && !downloading && (
              <div className="notice notice--error" role="alert">{status.error}</div>
            )}
            {status?.ready ? (
              <button type="button" className="btn btn--primary onb-next" onClick={() => setStep(3)}>Continue</button>
            ) : (
              <button type="button" className="btn btn--primary onb-next" onClick={() => downloadModels().catch(() => {})} disabled={downloading || !status}>
                {downloading
                  ? <>Downloading <span className="num">{formatBytes(done)} of {formatBytes(total)}</span></>
                  : status?.error ? 'Try again' : 'Download models'}
              </button>
            )}
          </>
        )}

        {step === 3 && (
          <>
            <h1>Add your first course</h1>
            <p>Pick a folder with one course’s lecture recordings, slides and notes. You can add more courses later from the Library.</p>
            <button
              type="button"
              className={`onb-folder ${dropProps['data-over'] ? 'is-over' : ''}`}
              onClick={async () => { const p = await pickFolder().catch(() => ''); if (p) setFolder(p); }}
              {...dropProps}
            >
              <span className="material-symbols-outlined" aria-hidden="true">folder_open</span>
              {folder || 'Choose a folder, or drop one here'}
            </button>
            {error && <div className="notice notice--error" role="alert">{error}</div>}
            <div className="onb-row">
              <button type="button" className="btn btn--quiet" onClick={trySample} disabled={sample?.state === 'downloading'}>
                {sample?.state === 'downloading'
                  ? <>Getting the sample course <span className="num">{Math.round((sample.progress || 0) * 100)}%</span></>
                  : 'Try a sample course'}
              </button>
              <button type="button" className="btn btn--quiet" onClick={finish}>Skip for now</button>
              <button type="button" className="btn btn--primary" onClick={finish} disabled={!folder}>Start indexing</button>
            </div>
            {sample?.state === 'failed' && <div className="notice notice--error" role="alert">{sample.error}</div>}
            <p className="onb-note">The sample is one MIT OpenCourseWare lecture with its slides (CC BY-NC-SA), about <span className="num">{sample?.size_mb || 160} MB</span>.</p>
          </>
        )}
      </div>
    </div>
  );
}
