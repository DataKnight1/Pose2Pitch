/* Read bounded records directly from File slices. No server, persistent storage or request fallback. */
const text = new TextDecoder('utf-8', {fatal: true});
const chunkMs = 8000, maxRecord = 64 * 1024 * 1024;
const invalid = 'This is not a valid Pose2Pitch v1 package. Choose a freshly exported .p2p file.';
const absent = 'This view was not exported for this selection. Choose a saved action or return to replay.';

/** Fail closed on damaged offsets, unsupported versions and mismatched matches. */
function check(ok) {
  if (!ok) throw new Error(invalid);
}

/** Decompress at most the advertised bytes, even if an untrusted gzip member claims a smaller size. */
async function decode(blob, size, hash) {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer()));
  if (Array.from(digest, n => n.toString(16).padStart(2, '0')).join('') !== hash) {
    throw new Error('An exported record failed its integrity check. Export the match again.');
  }
  const bytes = new Uint8Array(size);
  const reader = blob.stream().pipeThrough(new DecompressionStream('gzip')).getReader();
  let at = 0;
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      check(value.length + at <= size);
      bytes.set(value, at);
      at += value.length;
    }
  } finally { await reader.cancel(); }
  check(at === size);
  return JSON.parse(text.decode(bytes));
}

/** Open only the directory and core identity records. The match can be much larger than browser memory. */
export async function openPackage(file, kind = 'private') {
  if (!crypto.subtle || !globalThis.DecompressionStream) {
    throw new Error('Use a current browser with local file or HTTPS access and gzip support.');
  }
  check(file.size >= 24 && await file.slice(0, 8).text() === 'P2PFILE1');
  const end = await file.slice(-12).arrayBuffer();
  const length = new DataView(end).getUint32(0, true);
  const limit = file.size - length - 12;
  check(text.decode(end.slice(4)) === 'P2PINDEX' && length <= 16 * 1024 ** 2 && limit > 8);
  const index = JSON.parse(await file.slice(limit, -12).text());
  const {version, match_id: id, profile, records} = index;
  check(version === 1 && index.kind === kind && Number.isSafeInteger(id) && id > 0);
  check(['full', 'highlights'].includes(profile) && records && typeof records === 'object');
  const entries = new Map(Object.entries(records));
  for (const entry of entries.values()) {
    check(Array.isArray(entry) && entry.length === 4);
    const [offset, n, size, hash] = entry;
    check([offset, n, size].every(Number.isSafeInteger) && offset >= 8 && n > 0 && offset + n <= limit);
    check(size > 0 && size <= maxRecord && n <= maxRecord + 65536 && /^[a-f0-9]{64}$/.test(hash));
  }
  const cache = new Map();
  /** Share in-flight reads between control and replay. Retain at most four recent documents. */
  function read(key) {
    if (!entries.has(key)) throw new Error(absent);
    if (!cache.has(key)) {
      const [offset, size, plain, hash] = entries.get(key);
      cache.set(key, decode(file.slice(offset, offset + size), plain, hash));
      if (cache.size > 4) cache.delete(cache.keys().next().value);
    }
    return cache.get(key);
  }

  const [matches, meta, snapshots] = await Promise.all(['matches', 'meta', 'snapshots'].map(read));
  check(matches.length === 1 && matches[0].match_id === id && meta.match_id === id && meta.periods.length);
  const min = meta.min_clock_ms, max = meta.max_clock_ms;
  check(Number.isSafeInteger(min) && Number.isSafeInteger(max) && max > min && max - min < 24 * 3600000);
  check(Array.isArray(snapshots) && snapshots.every(row => Array.isArray(row) && row.length === 5));
  for (let t = min; t <= max; t += chunkMs) check(entries.has('window/' + t));
  /** Playback clock at the start of the window containing this time. */
  const align = t => min + Math.floor((Math.max(min, t) - min) / chunkMs) * chunkMs;

  /** Select the exact playback interval. Adjacent exports share an endpoint and pose guards. */
  async function segment(start, duration, poses, signal) {
    check(Number.isFinite(start) && duration > 0 && duration <= 120000);
    const end = Math.min(max, start + duration);
    const frames = [], samples = [];
    for (let t = align(start); t <= max && (t < end || t === align(start)); t += chunkMs) {
      signal?.throwIfAborted();
      const chunk = await read('window/' + t);
      check(chunk.match_id === id && chunk.start_ms === t && chunk.pose_schema_version === '1');
      const byClock = new Map();
      for (const [clock, pid, x, y, radius] of await read('reach/' + t)) {
        if (!byClock.has(clock)) byClock.set(clock, new Map());
        byClock.get(clock).set(pid, {x, y, radius});
      }
      for (const frame of chunk.frames) {
        if (frame.clock_ms === t + chunkMs && frame.clock_ms < end) continue;
        if (frame.clock_ms >= start && frame.clock_ms <= end && frame.clock_ms > (frames.at(-1)?.clock_ms ?? -1)) {
          frames.push({...frame, disks: byClock.get(frame.clock_ms)});
        }
      }
      if (!poses) continue;
      for (const row of chunk.pose_samples) {
        const clock = row.clock_ms;
        if (!Number.isFinite(clock) || clock < start - 240 || clock > end + 240) continue;
        if (t > align(start) && clock < t || t + chunkMs < end && clock >= t + chunkMs) continue;
        samples.push(row);
      }
    }
    return {match_id: id, frames, pose_samples: samples, pose_schema_version: '1', start_ms: start, end_ms: end};
  }

  /** Match the event table's half, player, type, near-clock and paging filters. */
  async function events(q) {
    const all = await read('events');
    const clock = Number(q.get('clock_ms'));
    const period = meta.periods.find(p => clock >= p.clock_start_ms && clock <= p.clock_end_ms);
    const rows = all.events.filter(row => {
      if (q.has('clock_ms') && (!period || row.period !== period.period || Math.abs(row.clock_ms - clock) > 15000)) {
        return false;
      }
      return ['player_id', 'period', 'event_type'].every(k => !q.has(k) || String(row[k]) === q.get(k));
    });
    const offset = Number(q.get('offset') || 0);
    return {...all, total: rows.length, events: rows.slice(offset, offset + Number(q.get('limit') || 24))};
  }

  /** Match a saved analysis without inventing a prediction for another subject or timestamp. */
  async function request(url, {signal} = {}) {
    signal?.throwIfAborted();
    const [path, query] = url.split('?'), q = new URLSearchParams(query);
    const key = path.replace(/^\/api\//, '').replace(new RegExp('^matches/' + id + '/'), '');
    const period = Number(q.get('period'));
    const stamp = Number(q.get('timestamp_ms'));
    const player = Number(q.get('player_id'));
    const target = Number(q.get('target_player_id'));
    if (key === 'meta') return meta;
    if (key === 'segment') {
      return segment(Number(q.get('start_ms')), Number(q.get('duration_ms')), q.get('include_pose') === 'true', signal);
    }
    if (key === 'pitch-control') return (await read('window/' + Number(q.get('start_clock_ms')))).grid;
    if (key === 'events') return events(q);
    if (key === 'defensive-twin/episodes' && q.get('anatomy') === 'true') return read('anatomy');
    if (key === 'defensive-twin') {
      const row = snapshots.find(([p,t,a,b]) => p === period && t === stamp && (!player || a === player)
        && (!target || target === b));
      if (!row || Number(q.get('horizon_ms') || 1000) !== 1000) throw new Error(absent);
      return read('twin/' + row[4]);
    }
    const pid = key.match(/^players\/(\d+)\/(snapshot|timeline|options|vision|reachability)$/);
    if (pid) {
      const time = pid[2] === 'timeline' ? Number(q.get('center_ms')) : stamp;
      return read('sample/' + [period,time,pid[1]].join('/') + (pid[2] === 'snapshot' ? '' : '/' + pid[2]));
    }
    if (key === 'context' || key === 'space') {
      const row = snapshots.find(([p,t]) => p === period && t === stamp);
      if (!row) throw new Error(absent);
      return read('sample/' + [period,stamp,row[2],key].join('/'));
    }
    if (key.startsWith('episodes/') && key.endsWith('/pose')) {
      const board = await read(key.slice(0, -5));
      const {start_clock_ms: from, end_clock_ms: to, start_ms, end_ms} = board.window;
      const data = await segment(from, to - from, true, signal);
      const samples = data.pose_samples.filter(s => s.period === board.period && s.player_id === player
        && s.timestamp_ms >= start_ms && s.timestamp_ms <= end_ms);
      return {match_id: id, episode_id: board.episode_id, player_id: player, period: board.period,
        lineage: 'SOURCE', start_ms, end_ms, samples};
    }
    return read(key);
  }
  return {request, id, meta, matches, snapshots, kind, profile};
}
