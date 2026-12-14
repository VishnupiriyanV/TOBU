import { useState } from 'react';
import { OPTIONS, loadAppearance, saveAppearance } from '../lib/appearance';
import './AppearanceSetting.css';

const LABELS = {
  theme: 'Theme',
  accent: 'Accent colour',
  text: 'Text size',
  reading: 'Font for passages and transcripts',
};

// Theme, accent, text size and reading font. Applies at once; kept on this computer.
export default function AppearanceSetting() {
  const [a, setA] = useState(loadAppearance);
  const set = (key, value) => {
    const next = { ...a, [key]: value };
    setA(next);
    saveAppearance(next);
  };

  return (
    <section className="lt-setting ap" aria-labelledby="ap-title">
      <h2 id="ap-title">Appearance</h2>
      {Object.keys(OPTIONS).map((key) => (
        <div key={key} className="ap-row">
          <span className="ap-label" id={`ap-${key}`}>{LABELS[key]}</span>
          <div className={`seg ${key === 'accent' ? 'seg--swatches' : ''}`} role="radiogroup" aria-labelledby={`ap-${key}`}>
            {OPTIONS[key].map(([value, label]) => (
              <label key={value} className="seg-option" data-accent-swatch={key === 'accent' ? value : undefined}>
                <input type="radio" name={`ap-${key}`} value={value} checked={a[key] === value} onChange={() => set(key, value)} />
                {key === 'accent' && <span className="swatch" aria-hidden="true" />}
                <span className={key === 'reading' ? `ap-font ap-font--${value}` : undefined}>{label}</span>
              </label>
            ))}
          </div>
        </div>
      ))}
      <p className="lt-note">Kept on this computer. Changes apply at once.</p>
    </section>
  );
}
