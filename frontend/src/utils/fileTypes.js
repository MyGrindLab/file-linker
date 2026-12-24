// Mirrors FileService in backend/app/src/domain/services/file.py — the backend is the authority; change both.
//
// One list of upload-able extensions, grouped by how the viewer shows them.
// Checking it client-side turns a round-trip 400 into an instant message; the
// backend still validates every upload.

import { fileExtension } from './format';

/** Rendered inline as <img>. SVG is deliberately absent: it is text (see below). */
export const IMAGE_EXTENSIONS = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'avif', 'bmp', 'ico'];

/** Rendered inline as <video>. */
export const VIDEO_EXTENSIONS = ['mp4', 'm4v', 'webm', 'ogg', 'mov'];

/** Rendered inline as <audio>. */
export const AUDIO_EXTENSIONS = ['mp3', 'm4a', 'aac', 'wav', 'flac', 'oga', 'opus'];

/** Rendered by the PDF viewer. */
export const PDF_EXTENSIONS = ['pdf'];

/**
 * Shown as source text, never interpreted. SVG and HTML live here on purpose —
 * rendering them would run whatever markup/script the uploader put in them.
 */
export const TEXT_EXTENSIONS = [
  'txt', 'log', 'csv', 'tsv', 'json', 'xml', 'html', 'htm', 'md', 'markdown',
  'yaml', 'yml', 'toml', 'ini', 'conf', 'sql', 'srt', 'vtt', 'css', 'svg',
  'c', 'h', 'cpp', 'hpp', 'cs', 'java', 'go', 'rs', 'kt', 'swift',
];

/** Allowed, but browsers can't preview them — the viewer offers a download. */
export const DOWNLOAD_ONLY_EXTENSIONS = {
  image: ['heic', 'heif', 'tif', 'tiff'],
  video: ['mkv', 'avi', 'wmv', '3gp'],
  document: ['docx', 'xlsx', 'pptx', 'odt', 'ods', 'odp', 'epub'],
  archive: ['zip', '7z', 'rar', 'tar', 'gz', 'tgz', 'bz2', 'xz'],
};

const PREVIEW_KINDS = [
  ['image', IMAGE_EXTENSIONS],
  ['video', VIDEO_EXTENSIONS],
  ['audio', AUDIO_EXTENSIONS],
  ['pdf', PDF_EXTENSIONS],
  ['text', TEXT_EXTENSIONS],
];

/** Every extension the backend accepts, lowercase, no dot. */
export const ALLOWED_EXTENSIONS = [
  ...PREVIEW_KINDS.flatMap(([, exts]) => exts),
  ...Object.values(DOWNLOAD_ONLY_EXTENSIONS).flat(),
];

/** Value for `<input type="file" accept>`: ".jpg,.jpeg,...". */
export const ACCEPT = ALLOWED_EXTENSIONS.map((ext) => `.${ext}`).join(',');

/**
 * User-facing grouping for "what can I upload" copy.
 * @type {{label: string, exts: string[]}[]}
 */
export const FORMAT_GROUPS = [
  { label: 'Images', exts: [...IMAGE_EXTENSIONS, ...DOWNLOAD_ONLY_EXTENSIONS.image] },
  { label: 'Video', exts: [...VIDEO_EXTENSIONS, ...DOWNLOAD_ONLY_EXTENSIONS.video] },
  { label: 'Audio', exts: AUDIO_EXTENSIONS },
  { label: 'Documents', exts: [...PDF_EXTENSIONS, ...DOWNLOAD_ONLY_EXTENSIONS.document] },
  { label: 'Text & code', exts: TEXT_EXTENSIONS },
  { label: 'Archives', exts: DOWNLOAD_ONLY_EXTENSIONS.archive },
];

const ALLOWED = new Set(ALLOWED_EXTENSIONS);

/**
 * Lowercased last extension; '' for no dot, a dotfile (".env") or a trailing dot.
 * @param {string|null|undefined} name
 * @returns {string}
 */
function extensionOf(name) {
  return fileExtension(name).toLowerCase();
}

/**
 * Would the backend accept a file with this name?
 * @param {string|null|undefined} name
 * @returns {boolean}
 */
export function isAllowedFile(name) {
  const ext = extensionOf(name);
  return ext !== '' && ALLOWED.has(ext);
}

/**
 * How the viewer should present a file.
 * @param {string|null|undefined} filename
 * @returns {'image'|'video'|'audio'|'pdf'|'text'|'unsupported'}
 */
export function previewKind(filename) {
  const ext = extensionOf(filename);
  if (!ext) return 'unsupported';
  const match = PREVIEW_KINDS.find(([, exts]) => exts.includes(ext));
  return match ? /** @type {'image'|'video'|'audio'|'pdf'|'text'} */ (match[0]) : 'unsupported';
}
