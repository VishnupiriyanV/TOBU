// Small display helpers shared by Search and Library.

export const TYPE_META = {
  video: { icon: 'smart_display', label: 'Lecture', className: 'type-video' },
  audio: { icon: 'graphic_eq', label: 'Recording', className: 'type-audio' },
  pdf:   { icon: 'picture_as_pdf',    label: 'Slides',  className: 'type-pdf' },
  note:  { icon: 'sticky_note_2', label: 'Notes',   className: 'type-note' },
};

const AUDIO_RE = /\.(mp3|m4a|wav|ogg|opus|flac|aac)$/i;

// Recordings with a timeline: lectures (video) and audio recordings.
export const isTimed = (t) => t === 'video' || t === 'audio';

export function typeOf(item) {
  const t = (item?.source_type || '').toLowerCase();
  if (TYPE_META[t]) return t;
  const name = item?.file_name || item?.file_path || '';
  if (/\.pdf$/i.test(name)) return 'pdf';
  if (/\.(md|txt)$/i.test(name)) return 'note';
  if (AUDIO_RE.test(name)) return 'audio';
  return 'video';
}

export function baseName(path) {
  return (path || '').split(/[/\\]/).pop();
}

export function folderName(path) {
  const parts = (path || '').split(/[/\\]/);
  return parts.length > 1 ? parts[parts.length - 2] : '';
}

export function formatTimestamp(seconds) {
  if (seconds == null || isNaN(seconds)) return '';
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

export function formatDuration(seconds) {
  if (!seconds) return '';
  const m = Math.round(seconds / 60);
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m` : `${m} min`;
}

// Where in the file a result points: "12:31" for a lecture, "Page 7" for slides.
export function locationLabel(item) {
  const t = typeOf(item);
  if (item?.start == null) return '';
  if (isTimed(t)) return formatTimestamp(Number(item.start));
  if (t === 'pdf') return `Page ${item.start}`;
  return '';
}

export function citation(item) {
  const loc = locationLabel(item);
  const name = item.file_name || baseName(item.file_path);
  return loc ? `${name} (${loc})` : name;
}

const STAGES = {
  checking_hash: 'Checking file',
  extract_audio: 'Extracting audio',
  read_duration: 'Reading video',
  transcribing: 'Transcribing',
  cleanup_temp_audio: 'Transcribing',
  summarizing: 'Summarising',
  save_sql: 'Saving',
  save_semantic_vectors: 'Building search index',
  save_summary_vector: 'Building search index',
  index_visual_frames: 'Reading the screen',
  linking_slides: 'Linking slides',
  starting: 'Starting',
  retrying: 'Retrying',
  process_pdf: 'Reading slides',
  process_text: 'Reading notes',
};

export function stageLabel(stage) {
  return STAGES[stage] || 'Waiting';
}

// "about 25 min left", "about 40 s left", or '' when unknown.
export function timeLeft(seconds) {
  if (seconds == null || !isFinite(seconds)) return '';
  if (seconds < 60) return 'under a minute left';
  const m = Math.round(seconds / 60);
  if (m < 60) return `about ${m} min left`;
  return `about ${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')} min left`;
}

export function formatBytes(bytes) {
  if (!bytes) return '0 MB';
  const mb = bytes / 1024 / 1024;
  return mb >= 1000 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
}
