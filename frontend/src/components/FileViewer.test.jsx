import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import FileViewer from './FileViewer';

vi.mock('react-pdf', () => ({
  Document: () => null,
  Page: () => null,
  pdfjs: { GlobalWorkerOptions: {} },
}));

function mockFile(name, body, type) {
  // jsdom's Blob has no .text(); the viewer reads text previews through it.
  const blob = new Blob([body], { type });
  blob.text = async () => body;
  globalThis.fetch = vi.fn(async () => ({
    ok: true,
    status: 200,
    blob: async () => blob,
    headers: new Headers({
      'content-disposition': `inline; filename*=UTF-8''${encodeURIComponent(name)}`,
    }),
  }));
}
function renderViewer() {
  return render(<MemoryRouter><FileViewer filename="abc123" /></MemoryRouter>);
}

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:mock');
  URL.revokeObjectURL = vi.fn();
  window.matchMedia = vi.fn(() => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('FileViewer previews', () => {
  it('renders an <audio> player for mp3', async () => {
    mockFile('song.mp3', 'ID3', 'audio/mpeg');
    const { container } = renderViewer();

    await screen.findByText('song.mp3');
    const audio = container.querySelector('audio');
    expect(audio).not.toBeNull();
    expect(audio).toHaveAttribute('src', 'blob:mock');
    expect(container.querySelector('video')).toBeNull();
  });

  it('shows svg as source text, never as an image', async () => {
    const markup = '<svg onload="alert(1)"></svg>';
    mockFile('logo.svg', markup, 'text/plain; charset=utf-8');
    const { container } = renderViewer();

    expect(await screen.findByText(markup)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('object, embed, iframe')).toBeNull();
  });

  it('offers a download box for zip', async () => {
    mockFile('pack.zip', 'PK', 'application/octet-stream');
    const { container } = renderViewer();

    expect(await screen.findByText('Preview not available for this file type.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Download file' })).toHaveAttribute('download', 'pack.zip');
    expect(container.querySelector('audio, video, img, iframe')).toBeNull();
  });
});
