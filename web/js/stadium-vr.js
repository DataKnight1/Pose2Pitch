import * as THREE from './vendor/three.module.min.js';

/** Optional WebXR projection of the same scene. Local headset motion stays independent of pose or gaze. */
export class StadiumVR {
  /** Keep the XR camera separate so headset tracking cannot overwrite the user's desktop view. */
  constructor(match) {
    this.match = match;
    this.rig = new THREE.Group();
    this.head = new THREE.PerspectiveCamera(75, 1, .05, 300);
    this.rig.add(this.head);
    this.active = false;
  }

  /** Notify the host to transfer its playback tick between the browser and the XR frame loop. */
  notify(active) {
    this.active = active;
    this.match.canvas.dispatchEvent(new CustomEvent('vrchange', { detail: { active } }));
  }

  /** Request a headset from a user gesture and set the opening yaw once, facing the tracked ball. */
  async enter(tick) {
    const { renderer, selected, frame } = this.match;
    if (this.session || this.requesting) return;
    if (!navigator.xr || !renderer || !this.match.active) throw new Error('VR is unavailable in this browser.');
    const ball = frame?.ball;
    if (!selected || !Number.isFinite(ball?.x) || !Number.isFinite(ball?.y)) {
      throw new Error('Choose a tracked player and a frame with the ball to enter VR.');
    }
    const dx = ball.x - selected.x, dy = ball.y - selected.y;
    if (Math.hypot(dx, dy) < .001) throw new Error('Choose a frame with the ball away from the player.');
    this.requesting = true;
    const { xr } = renderer;
    try {
      const session = await navigator.xr.requestSession('immersive-vr');
      if (this.match.disposed || !this.match.active) {
        await session.end();
        return;
      }
      this.session = session;
      this.rig.rotation.y = Math.atan2(-dx, dy);
      this.match.scene.add(this.rig);
      session.addEventListener('select', () => this.match.canvas.dispatchEvent(new Event('vrselect')));
      xr.enabled = true;
      xr.setReferenceSpaceType('local');
      await xr.setSession(session);
      if (this.match.disposed || !xr.isPresenting) {
        await this.exit();
        return;
      }
      /** Three has restored the output framebuffer before this event. */
      const finish = () => {
        xr.removeEventListener('sessionend', finish);
        this.restore();
      };
      xr.addEventListener('sessionend', finish);
      this.notify(true);
      renderer.setAnimationLoop(time => {
        tick?.(time);
        const point = this.match.selected;
        if (!point || this.match.disposed || !this.match.active || this.ending) {
          void this.exit();
          return;
        }
        this.rig.position.set(point.x, 1.65, -point.y);
        this.match.drawScene(this.head, true);
      });
    } catch (error) {
      await this.exit();
      this.restore();
      throw error;
    } finally {
      this.requesting = false;
    }
  }

  /** Do not continue an immersive session after a missing player, a route change or teardown. */
  async exit() {
    if (!this.session || this.ending) return;
    this.ending = true;
    try { await this.session.end(); }
    catch (_) { this.restore(); }
  }

  /** Return to desktop rendering, including after a cancelled or rejected session. */
  restore() {
    const { renderer } = this.match;
    this.session = null;
    this.ending = false;
    this.rig.removeFromParent();
    renderer.setAnimationLoop(null);
    renderer.xr.enabled = false;
    if (this.active) this.notify(false);
    if (!this.match.disposed) {
      this.match.resize();
      this.match.render();
    }
  }
}
