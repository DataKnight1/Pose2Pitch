/* Scroll from the stadium's outside to the pitch. The page position is the only state. */

/** Landing needs the end of the flight. Leaving needs a deliberate scroll, not the nudge of a focused control. */
const ARRIVED = .985, LEFT = .94;

/** Share of the flight covered by this scroll position, 0 outside the stadium and 1 on the pitch. */
export function flightProgress(top, flight) {
  return flight > 0 ? Math.min(1, Math.max(0, -top / flight)) : 1;
}

/** Follow the scroll through `host`, whose sticky `stage` shows the match. */
export function createDescent({host, stage, isReducedMotion, onMove}) {
  let progress = -1, docked = null, frame = 0, active = false;

  /** Scroll distance of the flight. The rest of the host keeps the pitch still before the findings. */
  const flight = () => host.querySelector('.descent-flight').offsetHeight;

  /** Read the page position, with one step instead of a flight for reduced motion. */
  function measure(force = false) {
    frame = 0;
    if (!active || document.fullscreenElement) return;
    const raw = flightProgress(host.getBoundingClientRect().top, flight());
    const next = raw >= (docked ? LEFT : ARRIVED) ? 1 : isReducedMotion() ? Number(raw > .5) : raw;
    if (next === progress && !force) return;
    progress = next;
    host.style.setProperty('--descent', progress.toFixed(4));
    const arrived = progress === 1;
    if (arrived !== docked) {
      docked = arrived;
      stage.dataset.docked = String(docked);
      document.documentElement.dataset.docked = String(docked);
      for (const part of stage.querySelectorAll('[data-when]')) part.inert = (part.dataset.when === 'docked') !== docked;
    }
    onMove(progress, docked);
  }
  /** Coalesce scroll and resize events into one measurement per frame. */
  function schedule() { if (active && !frame) frame = requestAnimationFrame(() => measure()); }
  window.addEventListener('scroll', schedule, {passive: true});
  window.addEventListener('resize', schedule, {passive: true});

  let flightFrame = 0;
  /** Stop the automatic approach when the user enters manually or leaves the match. */
  function stop() {
    cancelAnimationFrame(flightFrame);
    flightFrame = 0;
    delete host.dataset.automatic;
  }

  return {
    /** Ease the introductory camera and wordmark along the same path used by manual scrolling. */
    enter() {
      stop();
      host.dataset.automatic = 'true';
      const start = performance.now(), origin = window.scrollY + host.getBoundingClientRect().top;
      /** Keep the flight independent of the drawing frame rate. */
      function advance(now) {
        if (!active || docked) return stop();
        const t = isReducedMotion() ? 1 : Math.max(0, Math.min(1, (now - start) / 2350));
        window.scrollTo({top: origin + (flight() + 1) * t * t * (3 - 2 * t), behavior: 'instant'});
        measure();
        if (t < 1 && !docked) flightFrame = requestAnimationFrame(advance);
        else stop();
      }
      flightFrame = requestAnimationFrame(advance);
    },
    get progress() { return Math.max(0, progress); },
    get docked() { return Boolean(docked); },
    /** Follow the page only while the match page is shown. */
    setActive(value) { stop(); active = value; if (active) measure(true); },
    /** Recompute after a motion preference change. */
    refresh() { measure(true); },
    /** Go to the pitch, or back outside. */
    go(pitch, {instant = false} = {}) {
      stop();
      const start = window.scrollY + host.getBoundingClientRect().top;
      const behavior = instant || isReducedMotion() ? 'instant' : 'smooth';
      window.scrollTo({top: pitch ? Math.ceil(start + flight()) + 1 : 0, behavior});
      if (behavior === 'instant') measure();
    },
  };
}
