/* Tap shoe sound synthesis (Web Audio), one recipe per action.
 *
 * A tap shoe has a metal plate under the ball (toe tap) and one under the heel.
 * Every sound is built from up to three layers:
 *   hit    - metal plate striking wood: a very short noise burst exciting a few
 *            inharmonic resonances (toe plate brighter, heel plate lower)
 *   thump  - the body landing on the floor (only when weight goes down)
 *   swish  - a glancing scrape (brush, spank, scuff, scrape) before the tick
 * `at` is an offset in seconds relative to the moment of the sound: a brush's
 * swish starts slightly before the tick that lands on the count.
 */
"use strict";

const PLATES = {
  toe:  { res: [3150, 4620, 6880], q: 22, decay: 0.055, click: 3000 },
  heel: { res: [2050, 3180, 4950], q: 18, decay: 0.075, click: 1700 },
};

const TAP_RECIPES = {
  toe:    [{ hit: "toe", gain: 0.55 }],
  ball:   [{ hit: "toe", gain: 0.8 }, { thump: 140, gain: 0.3 }],
  change: [{ hit: "toe", gain: 0.75 }, { thump: 140, gain: 0.28 }],
  land:   [{ hit: "toe", gain: 0.85 }, { thump: 120, gain: 0.45 }],
  hop:    [{ hit: "toe", gain: 0.85 }, { thump: 115, gain: 0.5 }],
  leap:   [{ hit: "toe", gain: 0.95 }, { thump: 100, gain: 0.6 }],
  heel:   [{ hit: "heel", gain: 0.8 }, { thump: 110, gain: 0.35 }],
  dig:    [{ hit: "heel", gain: 0.95 }, { thump: 135, gain: 0.25 }],
  step:   [{ hit: "toe", gain: 0.8 }, { hit: "heel", gain: 0.5, at: 0.008 }, { thump: 110, gain: 0.5 }],
  stamp:  [{ hit: "toe", gain: 1.0 }, { hit: "heel", gain: 0.9, at: 0.006 }, { thump: 85, gain: 0.9 }],
  stomp:  [{ hit: "toe", gain: 1.0 }, { hit: "heel", gain: 0.85, at: 0.005 }, { thump: 95, gain: 0.7 }],
  jump:   [{ hit: "toe", gain: 0.9 }, { hit: "heel", gain: 0.8, at: 0.01 }, { thump: 90, gain: 0.8 }],
  brush:  [{ swish: 4200, dur: 0.045, gain: 0.65, at: -0.03 }, { hit: "toe", gain: 0.6, short: true }],
  spank:  [{ swish: 5200, dur: 0.03, gain: 0.6, at: -0.02 }, { hit: "toe", gain: 0.55, short: true }],
  pull:   [{ swish: 5000, dur: 0.03, gain: 0.55, at: -0.02 }, { hit: "toe", gain: 0.5, short: true }],
  scuff:  [{ swish: 2800, dur: 0.045, gain: 0.65, at: -0.03 }, { hit: "heel", gain: 0.6, short: true }],
  chug:   [{ swish: 2600, dur: 0.05, gain: 0.35, at: -0.04 }, { hit: "heel", gain: 0.7 }, { thump: 120, gain: 0.4 }],
  scrape: [{ swish: 3400, dur: 0.1, gain: 0.55, at: -0.07, q: 0.7 }, { hit: "toe", gain: 0.3, short: true }],
};

class TapSynth {
  constructor() {
    this.ctx = null;
    this.out = null;
    this.volume = 0.8;
    this.live = []; // scheduled sources, so they can be cancelled on seek / pause
  }

  ensure() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      this.init(new AC({ latencyHint: "interactive" }));
    }
    if (this.ctx.state === "suspended" && this.ctx.resume) this.ctx.resume();
    return this.ctx;
  }

  /** Build the output chain on any (also offline) audio context. */
  init(ctx) {
    {
      this.ctx = ctx;
      const comp = this.ctx.createDynamicsCompressor(); // dense passages must not clip
      comp.threshold.value = -10; comp.ratio.value = 6; comp.attack.value = 0.002; comp.release.value = 0.08;
      this.out = this.ctx.createGain();
      this.out.gain.value = this.volume;
      const headroom = this.ctx.createGain();
      headroom.gain.value = 0.6;
      // soft limiter: transients faster than the compressor are rounded off, never hard-clipped
      const limiter = this.ctx.createWaveShaper();
      const curve = new Float32Array(2048);
      for (let i = 0; i < curve.length; i++) curve[i] = 0.95 * Math.tanh((i / (curve.length - 1)) * 4 - 2);
      limiter.curve = curve;
      limiter.oversample = "none"; // oversampling filters overshoot the ceiling
      this.out.connect(comp).connect(headroom).connect(limiter).connect(this.ctx.destination);
      const n = Math.floor(this.ctx.sampleRate * 0.5);
      this.noise = this.ctx.createBuffer(1, n, this.ctx.sampleRate);
      const d = this.noise.getChannelData(0);
      for (let i = 0; i < n; i++) d[i] = Math.random() * 2 - 1;
    }
    return this.ctx;
  }

  setVolume(v) {
    this.volume = v;
    if (this.out) this.out.gain.setTargetAtTime(v, this.ctx.currentTime, 0.02);
  }

  now() { return this.ctx ? this.ctx.currentTime : 0; }

  cancel() {
    const t = this.now();
    for (const src of this.live) { try { src.stop(t); } catch (e) { /* already stopped */ } }
    this.live = [];
  }

  /** Schedule the sound of `action` for `foot` at audio-context time `when`. */
  play(action, foot, when, accent = false) {
    const ctx = this.ctx || this.ensure();
    const recipe = TAP_RECIPES[action] || TAP_RECIPES.ball;
    const rnd = (a) => 1 + (Math.random() - 0.5) * a;
    const shoe = foot === "L" ? 0.985 : 1.015;   // the two shoes never sound identical
    const amp = (accent ? 1.15 : 1) * rnd(0.2);
    const pan = ctx.createStereoPanner();
    pan.pan.value = foot === "L" ? -0.35 : 0.35;
    pan.connect(this.out);
    for (const layer of recipe) {
      const t0 = Math.max(ctx.currentTime, when + (layer.at || 0));
      if (layer.hit) this._hit(PLATES[layer.hit], t0, layer.gain * amp, shoe * rnd(0.04), layer.short, pan);
      else if (layer.thump) this._thump(layer.thump * rnd(0.08), t0, layer.gain * amp, pan);
      else if (layer.swish) this._swish(layer.swish * shoe * rnd(0.1), layer.dur, layer.q || 1.2, t0, layer.gain * amp, pan);
    }
    // prune finished sources now and then
    if (this.live.length > 400) this.live = this.live.slice(-200);
  }

  _noise(t0, dur) {
    const src = this.ctx.createBufferSource();
    src.buffer = this.noise;
    src.start(t0, Math.random() * 0.2, dur + 0.01);
    this.live.push(src);
    return src;
  }

  _env(t0, peak, decay, attack = 0.0008) {
    const g = this.ctx.createGain();
    g.gain.setValueAtTime(0, t0);
    g.gain.linearRampToValueAtTime(peak, t0 + attack);
    g.gain.setTargetAtTime(0, t0 + attack, decay / 4);
    return g;
  }

  _hit(plate, t0, gain, tune, short, dest) {
    const decay = plate.decay * (short ? 0.55 : 1);
    // the click of metal on wood
    const click = this._noise(t0, 0.012);
    const hp = this.ctx.createBiquadFilter(); hp.type = "highpass"; hp.frequency.value = plate.click * tune;
    click.connect(hp).connect(this._env(t0, gain * 0.9, 0.008)).connect(dest);
    // the ring of the plate
    const exc = this._noise(t0, 0.006);
    const excEnv = this._env(t0, gain * 4, 0.004);
    exc.connect(excEnv);
    plate.res.forEach((f, i) => {
      const bp = this.ctx.createBiquadFilter();
      bp.type = "bandpass"; bp.frequency.value = f * tune; bp.Q.value = plate.q;
      const ring = this._env(t0, 3.5 / (i + 1), decay * (1 - i * 0.2));
      excEnv.connect(bp).connect(ring).connect(dest);
    });
  }

  _thump(f0, t0, gain, dest) {
    const osc = this.ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(f0 * 1.7, t0);
    osc.frequency.exponentialRampToValueAtTime(f0, t0 + 0.03);
    osc.connect(this._env(t0, gain * 0.9, 0.11, 0.002)).connect(dest);
    osc.start(t0); osc.stop(t0 + 0.25);
    this.live.push(osc);
    // a little low noise for the wooden floor
    const n = this._noise(t0, 0.05);
    const lp = this.ctx.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 600;
    n.connect(lp).connect(this._env(t0, gain * 0.35, 0.04)).connect(dest);
  }

  _swish(fc, dur, q, t0, gain, dest) {
    const n = this._noise(t0, dur);
    const bp = this.ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = fc; bp.Q.value = q;
    const g = this.ctx.createGain();
    g.gain.setValueAtTime(0, t0);
    g.gain.linearRampToValueAtTime(gain * 0.7, t0 + dur * 0.7); // grows while the foot slides
    g.gain.linearRampToValueAtTime(0, t0 + dur);
    n.connect(bp).connect(g).connect(dest);
  }
}

window.TapSynth = TapSynth;
window.TAP_RECIPES = TAP_RECIPES;
