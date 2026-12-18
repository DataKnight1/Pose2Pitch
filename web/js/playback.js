/** Monotonic playback clock of a frame (docs/architecture.md); legacy frames fall back to timestamp_ms. */
export const clockOf = frame => frame?.clock_ms ?? frame?.timestamp_ms;

/** Index of the last frame whose playback clock is <= timestamp (binary search); 0 if all are later, -1 when empty. */
export function frameAt(frames, timestamp) {
  if (!frames.length) return -1;
  let low = 0, high = frames.length - 1;
  while (low < high) {
    const mid = Math.ceil((low + high) / 2);
    if (clockOf(frames[mid]) <= timestamp) low = mid;
    else high = mid - 1;
  }
  return low;
}

/** Windowed tracking playback: loads fixed-length clock windows, keeps an LRU cache, drives seek/play/pause. */
export class PlaybackController {
  /** Stores the loader, callbacks, window length (ms) and cache size; starts paused at time 0 with empty caches. */
  constructor({load, onFrame, onStatus, onError, onTime = () => {}, windowMs = 60000, cacheSize = 12}) {
    Object.assign(this, {load, onFrame, onStatus, onError, onTime});
    this.windowMs = windowMs;
    this.cacheSize = cacheSize;
    this.generation = 0;
    this.epoch = 0;
    this.cache = new Map();
    this.pending = new Map();
    this.speed = 1;
    this.frames = [];
    this.playing = false;
    this.loading = false;
    this.time = 0;
  }

  /** Switches to a match and clock range [min, max]: aborts loads, clears caches, pauses at min, reports status. */
  reset(matchId, min, max) {
    this.generation++;
    this.epoch++;
    for (const entry of this.pending.values()) entry.abort.abort();
    this.pending.clear();
    this.cache.clear();
    Object.assign(this, {matchId, min, max, time: min, frames: [], playing: false, loading: false});
    this.onStatus(this);
  }

  /** Start (ms) of the window holding timestamp, aligned to windowMs from min and clamped so the window ends by max. */
  windowStart(timestamp) {
    const aligned = this.min + Math.floor((timestamp - this.min) / this.windowMs) * this.windowMs;
    return Math.max(this.min, Math.min(aligned, this.max - this.windowMs));
  }

  /** Loaded frames covering timestamp (current window first, then the cache, marked most recent), or null. */
  cached(timestamp) {
    if (
      this.frames.length && timestamp >= clockOf(this.frames[0]) && timestamp <= clockOf(this.frames.at(-1))
    ) return this.frames;
    for (const [key, frames] of this.cache) {
      if (frames.length && timestamp >= clockOf(frames[0]) && timestamp <= clockOf(frames.at(-1))) {
        this.cache.delete(key); this.cache.set(key, frames);
        return frames;
      }
    }
    return null;
  }

  /** Promise of the frames of timestamp's window: cached, in flight or newly loaded (max 3 pending; oldest aborted). */
  request(timestamp, reload = false) {
    const start = this.windowStart(timestamp), epoch = this.epoch;
    if (!reload && this.cache.has(start)) return Promise.resolve(this.cache.get(start));
    if (this.pending.has(start)) return this.pending.get(start).promise;
    while (this.pending.size >= 3) {
      const oldest = this.pending.keys().next().value;
      this.pending.get(oldest).abort.abort();
      this.pending.delete(oldest);
    }
    const abort = new AbortController();
    const promise = Promise.resolve(
      this.load(this.matchId, start, this.windowMs, {signal: abort.signal})
    ).then(segment => {
      const frames = segment.frames || [];
      if (epoch === this.epoch && frames.length) {
        this.cache.set(start, frames);
        while (this.cache.size > this.cacheSize) this.cache.delete(this.cache.keys().next().value);
      }
      return frames;
    }).finally(() => {
      if (epoch === this.epoch && this.pending.get(start)?.abort === abort) this.pending.delete(start);
    });
    this.pending.set(start, {promise, abort});
    return promise;
  }

  /** While playing, loads the next window once loaded frames end within min(windowMs / 2, 12 s x speed) of now. */
  prefetch() {
    if (!this.playing || !this.frames.length) return;
    const end = clockOf(this.frames.at(-1));
    if (end >= this.max || end - this.time > Math.min(this.windowMs / 2, 12000 * this.speed)) return;
    const next = end + 100;
    if (!this.cached(next)) void this.request(next).catch(() => {});
  }

  /** Moves to timestamp (clamped to [min, max]), loading its window if needed; superseded seeks are ignored. */
  async seek(timestamp, {resume = false, reload = false} = {}) {
    const token = ++this.generation;
    this.time = Math.max(this.min, Math.min(this.max, timestamp));
    this.playing = resume;
    const target = this.time;
    this.onTime(target);
    const cached = reload ? null : this.cached(target);
    if (cached) {
      this.frames = cached;
      this.loading = false;
      this.onFrame(this.frames[frameAt(this.frames, target)], target);
      this.onStatus(this);
      return;
    }
    this.loading = true;
    this.onStatus(this);
    try {
      const frames = await this.request(target, reload);
      if (token !== this.generation) return;
      this.frames = frames;
      if (!this.frames.length) throw new Error('No tracking frames in this time window. Select another time.');
      this.onFrame(this.frames[frameAt(this.frames, target)], target);
    } catch (error) {
      if (token !== this.generation) return;
      this.playing = false;
      this.onError(error);
    } finally {
      if (token === this.generation) {
        this.loading = false;
        this.onStatus(this);
      }
    }
  }

  /** Toggles play/pause; when paused at the end, restarts from min and plays. */
  toggle() {
    if (this.time >= this.max && !this.playing) {
      void this.seek(this.min, {resume: true});
      return;
    }
    this.playing = !this.playing;
    this.onStatus(this);
  }

  /** Stops playback and reports status. */
  pause() {
    this.playing = false;
    this.onStatus(this);
  }

  /** Advances the clock by elapsed ms x speed while playing (steps over 1 s ignored); seeks a new window if needed. */
  advance(elapsed) {
    if (!this.playing || this.loading || !this.frames.length || elapsed > 1000) return;
    const target = Math.min(this.max, this.time + Math.max(0, elapsed) * this.speed);
    if (target > clockOf(this.frames.at(-1))) {
      const cached = this.cached(target);
      if (cached) {
        this.frames = cached;
      } else {
        void this.seek(target, {resume: true});
        return;
      }
    }
    this.time = target;
    this.onTime(target);
    this.onFrame(this.frames[frameAt(this.frames, target)], target);
    this.prefetch();
    if (target >= this.max) {
      this.playing = false;
      this.onStatus(this);
    }
  }
}
