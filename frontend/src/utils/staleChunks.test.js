import { afterEach, describe, expect, it, vi } from 'vitest';
import { reloadOnStaleChunks } from './staleChunks';

afterEach(() => vi.unstubAllGlobals());

describe('reloadOnStaleChunks', () => {
  it('reloads once, then lets a repeated failure through', () => {
    const reload = vi.fn();
    vi.stubGlobal('location', { reload });
    reloadOnStaleChunks();
    const fail = () => {
      const event = new Event('vite:preloadError', { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };

    expect(fail()).toBe(true);
    expect(fail()).toBe(false);
    expect(reload).toHaveBeenCalledOnce();
  });
});
