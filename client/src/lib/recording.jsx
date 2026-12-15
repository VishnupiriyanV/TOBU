import { useCallback, useEffect, useRef, useState } from 'react';
import { uploadRecording } from '../api';
import { RecordingContext } from './useRecording';

// A live recording belongs to the app, not to the Library page: a student can search
// mid-lecture while it keeps recording. The top bar shows it from every page.
export function RecordingProvider({ children, onSaved }) {
  const [state, setState] = useState('idle'); // idle, recording, saving
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(null); // message after the last save
  const rec = useRef(null);

  useEffect(() => {
    if (state !== 'recording') return undefined;
    const startedAt = rec.current.startedAt;
    const id = setInterval(() => setElapsed((Date.now() - startedAt) / 1000), 500);
    return () => clearInterval(id);
  }, [state]);

  // Closing the window mid-recording would lose it: ask first
  useEffect(() => {
    if (state === 'idle') return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [state]);

  const start = useCallback(async (course) => {
    setError(null);
    setSaved(null);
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
          setSaved('Recording saved. TOBU is transcribing it now.');
          onSaved?.();
        } catch (err) {
          setError(err.response?.data?.error?.message || 'The recording could not be saved.');
        } finally {
          setState('idle');
          setElapsed(0);
        }
      };
      recorder.start(10_000);
      rec.current = { recorder, stream, course, startedAt: Date.now() };
      setElapsed(0);
      setState('recording');
    } catch {
      setError('TOBU can’t use the microphone. Allow microphone access for TOBU and try again.');
    }
  }, [onSaved]);

  const stop = useCallback(() => {
    if (rec.current?.recorder.state === 'recording') rec.current.recorder.stop();
  }, []);

  return (
    <RecordingContext.Provider value={{ state, elapsed, error, saved, course: rec.current?.course, start, stop, clearSaved: () => setSaved(null) }}>
      {children}
    </RecordingContext.Provider>
  );
}
