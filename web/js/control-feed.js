/* Control grids for the pitch surface, loaded in windows just ahead of the playhead. */
import {controlAt} from './pitch-layers.js';

const WINDOW_MS = 8000;
const KEPT = 10;

/** Keeps the current window and the next one ready. A failed window is asked for again after a short wait. */
export class ControlFeed {
  /** `load(matchId, start, duration, {signal})` returns the window document; `onReady` runs when one arrives. */
  constructor({load, onReady}) {
    this.load = load;
    this.onReady = onReady;
    this.reset(null, 0, 0);
  }

  /** Switch match, or release everything with a null match. */
  reset(matchId, min, max) {
    this.abort?.abort();
    this.abort = new AbortController();
    this.matchId = matchId;
    this.min = min;
    this.max = max;
    this.windows = new Map();
    this.failed = false;
  }

  /** Request one window once, keeping only the most recent ones. */
  request(start) {
    if (this.matchId == null || start > this.max || this.windows.has(start)) return;
    const {signal} = this.abort, windows = this.windows;
    windows.set(start, null);
    for (const key of windows.keys()) {
      if (windows.size <= KEPT) break;
      if (key !== start) windows.delete(key);
    }
    this.load(this.matchId, start, WINDOW_MS, {signal}).then(body => {
      if (signal.aborted) return;
      windows.set(start, body.frames);
      this.failed = false;
      this.onReady();
    }, () => {
      if (signal.aborted) return;
      this.failed = true;
      this.onReady();
      setTimeout(() => windows.delete(start), 3000);
    });
  }

  /** Control grid at a clock, or null while it loads or where the source has no possession. */
  at(clock) {
    if (this.matchId == null) return null;
    const start = this.min + Math.floor((clock - this.min) / WINDOW_MS) * WINDOW_MS;
    this.request(start);
    this.request(start + WINDOW_MS);
    return controlAt(this.windows.get(start), clock);
  }
}
