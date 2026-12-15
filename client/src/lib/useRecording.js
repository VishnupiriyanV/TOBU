import { createContext, useContext } from 'react';

export const RecordingContext = createContext(null);
export const useRecording = () => useContext(RecordingContext);
