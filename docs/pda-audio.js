// All sound is synthesized locally. A failed or blocked audio device stays silent.
export class PdaAudio {
  constructor(host = globalThis) {
    this.host = host;
    this.enabled = true;
    try { this.enabled = host.localStorage?.getItem('stalkerweb.sfx.v1') !== 'off'; } catch {}
  }

  unlock() {
    if (!this.enabled) return;
    try {
      const Context = this.host.AudioContext || this.host.webkitAudioContext;
      if (!Context) return;
      if (!this.context || this.context.state === 'closed') {
        this.context = new Context();
        this.master = this.context.createGain();
        this.master.gain.value = 0.32;
        this.master.connect(this.context.destination);
        // A separate, limited bus gives the startup chord presence without
        // changing the level of the PDA's everyday mechanical sounds.
        this.bootGain = this.context.createGain();
        this.bootGain.gain.value = 0.85;
        if (this.context.createDynamicsCompressor) {
          this.bootLimiter = this.context.createDynamicsCompressor();
          this.bootLimiter.threshold.value = -10;
          this.bootLimiter.knee.value = 8;
          this.bootLimiter.ratio.value = 12;
          this.bootLimiter.attack.value = 0.003;
          this.bootLimiter.release.value = 0.18;
          this.bootGain.connect(this.bootLimiter);
          this.bootLimiter.connect(this.context.destination);
        } else this.bootGain.connect(this.context.destination);
        // Reuse a short noise buffer for every mechanical contact.
        this.noise = this.context.createBuffer(1, Math.ceil(this.context.sampleRate * 0.04), this.context.sampleRate);
        const samples = this.noise.getChannelData(0);
        for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1;
      }
      if (this.context.state === 'suspended' && (!this.resuming || this.bootPending)) {
        this.resuming = Promise.resolve(this.context.resume()).then(() => {
          this.resuming = null;
          const pending = this.pending;
          this.pending = null;
          if (this.bootPending && this.enabled) { this.bootPending = false; this.play('boot'); }
          else if (pending) this.play(pending);
        }, () => { this.resuming = null; this.pending = null; });
      } else if (this.context.state === 'running' && this.bootPending) {
        this.bootPending = false;
        this.play('boot');
      }
    } catch { /* Unsupported/restricted environments must never interrupt the UI. */ }
  }

  requestBoot() {
    if (!this.enabled) return;
    this.bootPending = true;
    this.unlock();
  }

  setEnabled(enabled) {
    this.enabled = enabled;
    try { this.host.localStorage?.setItem('stalkerweb.sfx.v1', enabled ? 'on' : 'off'); } catch {}
    // Cut off scheduled rattles too; do not replay them when sound is re-enabled.
    if (!enabled) { this.bootPending = false; this.silence(); }
    else this.unlock();
  }

  silence() {
    this.pending = null;
    try { this.context?.suspend()?.catch(() => {}); } catch {}
    for (const source of this.sources || []) { try { source.stop(); } catch {} }
    this.sources?.clear();
  }

  voice(time, duration, volume, frequency, noise = false, boot = false) {
    const ctx = this.context;
    const source = noise ? ctx.createBufferSource() : ctx.createOscillator();
    const envelope = ctx.createGain();
    let filter;
    if (noise) {
      source.buffer = this.noise;
      filter = ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.value = frequency;
      source.connect(filter);
      filter.connect(envelope);
    } else {
      source.type = 'sine';
      source.frequency.setValueAtTime(frequency, time);
      if (!boot) source.frequency.exponentialRampToValueAtTime(frequency * 0.65, time + duration);
      source.connect(envelope);
    }
    envelope.gain.setValueAtTime(0, time);
    envelope.gain.linearRampToValueAtTime(volume, time + (boot ? 0.14 : 0.002));
    envelope.gain.exponentialRampToValueAtTime(0.0001, time + duration);
    envelope.connect(boot ? this.bootGain : this.master);
    this.sources ??= new Set();
    this.sources.add(source);
    source.onended = () => { this.sources.delete(source); source.disconnect(); filter?.disconnect(); envelope.disconnect(); };
    source.start(time);
    source.stop(time + duration);
  }

  play(kind = 'click') {
    if (!this.enabled) return;
    if (this.context?.state !== 'running') {
      // The first keyboard action may arrive before resume() resolves.
      if (this.resuming) this.pending = kind;
      return;
    }
    try {
      const now = this.context.currentTime;
      // Bound overlapping voices during rapid input.
      if (now - (this.lastPlay ?? -1) < 0.045) return;
      this.lastPlay = now;
      const tick = (offset, gain = 0.12) => {
        this.voice(now + offset, 0.022, gain, 1100, true);
        this.voice(now + offset, 0.035, gain * 0.7, 135);
      };
      if (kind === 'boot') {
        // Warm, sustained chord with a soft upper shimmer.
        for (const [offset, duration, gain, frequency] of [
          [0, 1.05, 0.22, 261.63], [0.04, 1.1, 0.19, 329.63],
          [0.08, 1.15, 0.17, 392], [0.14, 1.05, 0.13, 523.25],
          [0.20, 0.9, 0.07, 659.25]
        ]) this.voice(now + offset, duration, gain, frequency, false, true);
      } else if (kind === 'generate') {
        for (const offset of [0, 0.035, 0.083, 0.12, 0.18, 0.235]) tick(offset, 0.075);
        this.voice(now + 0.29, 0.12, 0.10, 205);
      } else if (kind === 'tab') {
        tick(0, 0.08);
        this.voice(now, 0.055, 0.10, 290);
        this.voice(now + 0.065, 0.07, 0.08, 210);
      } else tick(0);
    } catch { /* Includes partial Web Audio implementations in headless browsers. */ }
  }
}
