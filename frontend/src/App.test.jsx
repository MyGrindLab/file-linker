import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render } from '@testing-library/react';
import App from './App';
import { emitToast, subscribeToToasts } from './utils/toast';

// pdf.js needs browser APIs (DOMMatrix, workers) that jsdom does not have.
vi.mock('react-pdf', () => ({
  Document: () => null,
  Page: () => null,
  pdfjs: { GlobalWorkerOptions: {} },
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('App', () => {
  it('renders the home page without crashing', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{}', { status: 200 }));
    let container;
    await act(async () => {
      ({ container } = render(<App />));
    });
    expect(container.innerHTML).not.toBe('');
  });
});

describe('toast', () => {
  it('delivers messages to subscribers until they unsubscribe', () => {
    const seen = [];
    const unsubscribe = subscribeToToasts((t) => seen.push(t));
    emitToast('saved', 'success');
    unsubscribe();
    emitToast('ignored');
    expect(seen).toHaveLength(1);
    expect(seen[0]).toMatchObject({ message: 'saved', type: 'success' });
  });
});
