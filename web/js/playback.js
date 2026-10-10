/** Monotonic playback clock of a frame (ADR-0004); legacy frames fall back to timestamp_ms. */
export const clockOf = frame => frame?.clock_ms ?? frame?.timestamp_ms;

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

export class PlaybackController {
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

  reset(matchId, min, max) {
    this.generation++;
    this.epoch++;
    for (const entry of this.pending.values()) entry.abort.abort();
    this.pending.clear();
    this.cache.clear();
    Object.assign(this, {matchId, min, max, time: min, frames: [], playing: false, loading: false});
    this.onStatus(this);
  }

  windowStart(timestamp) {
    const aligned = this.min + Math.floor((timestamp - this.min) / this.windowMs) * this.windowMs;
    return Math.max(this.min, Math.min(aligned, this.max - this.windowMs));
  }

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

  prefetch() {
    if (!this.playing || !this.frames.length) return;
    const end = clockOf(this.frames.at(-1));
    if (end >= this.max || end - this.time > Math.min(this.windowMs / 2, 12000 * this.speed)) return;
    const next = end + 100;
    if (!this.cached(next)) void this.request(next).catch(() => {});
  }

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

  toggle() {
    if (this.time >= this.max && !this.playing) {
      void this.seek(this.min, {resume: true});
      return;
    }
    this.playing = !this.playing;
    this.onStatus(this);
  }

  pause() {
    this.playing = false;
    this.onStatus(this);
  }

  advance(elapsed) {
    if (!this.playing || this.loading || !this.frames.length || elapsed > 1000) return;
    const target = Math.min(this.max, this.time + Math.max(0, elapsed) * this.speed);
    if (target > clockOf(this.frames.at(-1))) {
      const cached = this.cached(target);
      if (cached) { this.frames = cached; }
      else {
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
