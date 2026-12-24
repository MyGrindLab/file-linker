import { describe, expect, it } from 'vitest';
import { ACCEPT, ALLOWED_EXTENSIONS, FORMAT_GROUPS, isAllowedFile, previewKind } from './fileTypes';

// Same literal list as EXPECTED_ALLOWED in backend/tests/test_file_headers.py.
const BACKEND_ALLOWED = [
  'jpg', 'jpeg', 'png', 'gif', 'webp', 'avif', 'bmp', 'ico',
  'mp4', 'm4v', 'webm', 'ogg', 'mov',
  'mp3', 'm4a', 'aac', 'wav', 'flac', 'oga', 'opus',
  'pdf',
  'txt', 'log', 'csv', 'tsv', 'json', 'xml', 'html', 'htm', 'md', 'markdown',
  'yaml', 'yml', 'toml', 'ini', 'conf', 'sql', 'srt', 'vtt', 'css', 'svg',
  'c', 'h', 'cpp', 'hpp', 'cs', 'java', 'go', 'rs', 'kt', 'swift',
  'heic', 'heif', 'tif', 'tiff', 'mkv', 'avi', 'wmv', '3gp', 'docx', 'xlsx',
  'pptx', 'odt', 'ods', 'odp', 'epub', 'zip', '7z', 'rar', 'tar', 'gz', 'tgz',
  'bz2', 'xz',
];

describe('ALLOWED_EXTENSIONS', () => {
  it('equals the backend allowlist exactly', () => {
    expect([...ALLOWED_EXTENSIONS].sort()).toEqual([...BACKEND_ALLOWED].sort());
    expect(new Set(ALLOWED_EXTENSIONS).size).toBe(ALLOWED_EXTENSIONS.length);
  });

  it('is covered by FORMAT_GROUPS without extras', () => {
    const grouped = FORMAT_GROUPS.flatMap((g) => g.exts);
    expect([...grouped].sort()).toEqual([...BACKEND_ALLOWED].sort());
  });
});

describe('ACCEPT', () => {
  it('is a comma-separated, dot-prefixed list of every extension', () => {
    expect(ACCEPT.split(',')).toEqual(ALLOWED_EXTENSIONS.map((e) => `.${e}`));
    expect(ACCEPT).toMatch(/^\.[a-z0-9]+(,\.[a-z0-9]+)*$/);
    expect(ACCEPT).not.toContain(' ');
  });
});

describe('previewKind', () => {
  it.each([
    ['a.png', 'image'], ['a.jpg', 'image'], ['a.webp', 'image'], ['a.ico', 'image'],
    ['a.mp4', 'video'], ['a.webm', 'video'], ['a.mov', 'video'],
    ['a.mp3', 'audio'], ['a.flac', 'audio'], ['a.opus', 'audio'], ['a.wav', 'audio'],
    ['a.pdf', 'pdf'],
    ['a.txt', 'text'], ['a.md', 'text'], ['a.json', 'text'], ['a.html', 'text'], ['a.go', 'text'],
    ['a.svg', 'text'],
    ['a.mkv', 'unsupported'], ['a.docx', 'unsupported'], ['a.zip', 'unsupported'],
    ['a.heic', 'unsupported'], ['a.exe', 'unsupported'],
  ])('%s -> %s', (name, kind) => {
    expect(previewKind(name)).toBe(kind);
  });

  it('is case-insensitive and uses the last extension', () => {
    expect(previewKind('PHOTO.JPG')).toBe('image');
    expect(previewKind('Song.Mp3')).toBe('audio');
    expect(previewKind('evil.exe.pdf')).toBe('pdf');
    expect(previewKind('report.pdf.exe')).toBe('unsupported');
  });

  it.each(['.env', 'README', 'a.', '', null, undefined])('%j -> unsupported', (name) => {
    expect(previewKind(name)).toBe('unsupported');
  });

  it('never classifies svg as image', () => {
    expect(previewKind('logo.svg')).not.toBe('image');
  });
});

describe('isAllowedFile', () => {
  it.each(['a.docx', 'PHOTO.JPG', 'evil.exe.pdf', 'a.svg', 'a.zip'])('accepts %s', (name) => {
    expect(isAllowedFile(name)).toBe(true);
  });

  it.each([
    'a.exe', 'a.docm', 'a.rtf', 'a.doc', 'report.pdf.exe', 'pdf', '.json', '.env', 'file.', '', null, undefined,
  ])('rejects %j', (name) => {
    expect(isAllowedFile(name)).toBe(false);
  });
});
