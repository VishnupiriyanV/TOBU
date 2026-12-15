import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Mascot from './Mascot';
import { finishTour } from '../lib/tour';
import './Tour.css';

// Five stops, each pointing at the real control. Missing targets (a narrow window hides the
// preview pane) fall back to a centred card, so the tour never breaks.
const STEPS = [
  {
    path: '/',
    target: '#search-q',
    title: 'Ask in your own words',
    text: 'Type a question the way you’d ask a classmate, like “how does a while loop work”. Press / from anywhere to jump back here.',
  },
  {
    path: '/',
    target: '.search-filters',
    title: 'Narrow it down',
    text: 'Pick lectures, slides or notes. Moments lists the best passages; Across the course follows one topic through every lecture.',
  },
  {
    path: '/',
    target: '.search-sheet',
    title: 'Land on the moment',
    text: 'Pick a result and the lecture plays from the second it was said, with the slide that was on screen. Slides open on the right page.',
  },
  {
    path: '/library',
    target: '.library-actions',
    title: 'Your courses live here',
    text: 'Add one folder per course. TOBU indexes new lectures in it by itself. You can also add a lecture from a link, or record one live.',
  },
  {
    path: '/settings',
    target: '.ap',
    title: 'Make it yours',
    text: 'Dark mode for late-night revision, colours, text size and transcription quality. Everything stays on this computer.',
  },
];

const GAP = 12;

export default function Tour({ onClose }) {
  const [i, setI] = useState(0);
  const [rect, setRect] = useState(null);
  const navigate = useNavigate();
  const nextRef = useRef(null);
  const step = STEPS[i];
  const last = i === STEPS.length - 1;

  const close = useCallback(() => { finishTour(); onClose(); }, [onClose]);

  useEffect(() => { navigate(step.path); }, [step.path, navigate]);

  // While the tour talks, it is the only panda on screen
  useEffect(() => {
    document.documentElement.dataset.touring = '';
    return () => { delete document.documentElement.dataset.touring; };
  }, []);

  // Follow the target: it may render a moment after navigation, or move on resize
  useLayoutEffect(() => {
    let frame;
    let tries = 0;
    const measure = () => {
      const el = document.querySelector(step.target);
      const r = el?.getBoundingClientRect();
      if (r && r.width > 0) setRect({ top: r.top, left: r.left, width: r.width, height: r.height });
      else if (tries++ < 30) { frame = requestAnimationFrame(measure); return; }
      else setRect(null);
    };
    measure();
    const onResize = () => { tries = 0; measure(); };
    window.addEventListener('resize', onResize);
    return () => { cancelAnimationFrame(frame); window.removeEventListener('resize', onResize); };
  }, [step.target, i]);

  useEffect(() => { nextRef.current?.focus({ preventScroll: true }); }, [i]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      if (e.key === 'ArrowRight') { e.preventDefault(); if (last) close(); else setI(i + 1); }
      if (e.key === 'ArrowLeft' && i > 0) { e.preventDefault(); setI(i - 1); }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [i, last, close]);

  // The card sits below the target when there is room, otherwise above, else centred
  let card = { top: '50%', left: '50%', transform: 'translate(-50%, -50%)' };
  if (rect) {
    const w = Math.min(400, window.innerWidth - 2 * GAP);
    const left = Math.min(Math.max(GAP, rect.left), window.innerWidth - w - GAP);
    const below = rect.top + rect.height + GAP;
    const midY = Math.min(Math.max(GAP, rect.top + rect.height / 2 - 110), window.innerHeight - 240);
    card = below + 220 < window.innerHeight
      ? { top: below, left }
      : rect.top - GAP - 220 > 0
        ? { top: rect.top - GAP, left, transform: 'translateY(-100%)' }
        : rect.left - w - GAP * 2 > 0 // a tall target (the preview pane): beside it
          ? { top: midY, left: rect.left - w - GAP * 2 }
          : { top: '50%', left: '50%', transform: 'translate(-50%, -50%)' };
  }
  const pad = 6;

  return (
    <div className="tour" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-text">
      <div
        className={`tour-spot ${rect ? '' : 'tour-spot--none'}`}
        style={rect ? { top: rect.top - pad, left: rect.left - pad, width: rect.width + pad * 2, height: rect.height + pad * 2 } : undefined}
        aria-hidden="true"
      />
      <div className="tour-card" style={card} key={i}>
        <div className="tour-head">
          <Mascot size="sm" mood={i === 0 ? 'wave' : 'idle'} />
          <h2 id="tour-title">{step.title}</h2>
          <span className="tour-rings" aria-label={`Step ${i + 1} of ${STEPS.length}`}>
            {STEPS.map((s, n) => <span key={s.title} className={n <= i ? 'is-done' : ''} />)}
          </span>
        </div>
        <p id="tour-text">{step.text}</p>
        <div className="tour-foot">
          <button type="button" className="btn btn--quiet" onClick={close}>Skip tour</button>
          {i > 0 && <button type="button" className="btn" onClick={() => setI(i - 1)}>Back</button>}
          <button type="button" className="btn btn--primary" ref={nextRef} onClick={() => (last ? close() : setI(i + 1))}>
            {last ? 'Start searching' : 'Next'}
          </button>
        </div>
      </div>
    </div>
  );
}
