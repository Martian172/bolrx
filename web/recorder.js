// Records the microphone as 16 kHz mono and hands out WAV pieces cut at pauses, so no word is split or lost.
const RATE = 16000;
const MIN = 25 * RATE, MAX = 45 * RATE;
const QUIET = 0.004; // below this a block counts as silence

export function toWav(samples) {
  const buf = new ArrayBuffer(44 + samples.length * 2), v = new DataView(buf);
  const str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); str(8, 'WAVEfmt ');
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, RATE, true); v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, 'data'); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, samples[i])) * 32767, true);
  return new Blob([buf], { type: 'audio/wav' });
}

const rms = a => { let t = 0; for (const x of a) t += x * x; return Math.sqrt(t / a.length); };

function join(blocks) {
  const out = new Float32Array(blocks.reduce((n, b) => n + b.length, 0));
  let o = 0;
  for (const b of blocks) { out.set(b, o); o += b.length; }
  return out;
}

export class Recorder {
  constructor({ onpiece, onlevel, onlost }) {
    Object.assign(this, { onpiece, onlevel, onlost });
    this.blocks = []; this.levels = []; this.size = 0; this.total = 0; this.paused = false;
  }

  async start(deviceId) {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('This browser cannot record. Open the app in Chrome or Edge.');
    const audio = { channelCount: 1, noiseSuppression: true, autoGainControl: true, echoCancellation: false, ...(deviceId ? { deviceId: { ideal: deviceId } } : {}) };
    try { this.stream = await navigator.mediaDevices.getUserMedia({ audio }); } catch (e) {
      throw new Error(e.name === 'NotAllowedError' ? 'The microphone is blocked. Click the icon beside the address bar, allow the microphone, and try again.'
        : e.name === 'NotFoundError' ? 'No microphone was found. Plug one in and try again.' : 'The microphone could not be started. Another app may be using it.');
    }
    this.ctx = new AudioContext({ sampleRate: RATE });
    await this.ctx.audioWorklet.addModule('/worklet.js');
    this.node = new AudioWorkletNode(this.ctx, 'tap', { numberOfOutputs: 0 });
    this.node.port.onmessage = e => this.take(e.data);
    this.ctx.createMediaStreamSource(this.stream).connect(this.node);
    this.stream.getAudioTracks()[0].onended = () => this.onlost?.();
    await this.ctx.resume();
  }

  get ms() { return this.total / RATE * 1000; }

  take(block) {
    if (this.paused) return;
    const level = rms(block);
    this.onlevel?.(level);
    if (!this.onpiece) return;
    this.blocks.push(block); this.levels.push(level); this.size += block.length; this.total += block.length;
    if (this.size < MIN) return;
    const avg = this.levels.reduce((a, b) => a + b, 0) / this.levels.length;
    const calm = this.levels.slice(-4).every(l => l < Math.max(QUIET, avg * 0.35));
    if (calm || this.size >= MAX) this.flush();
  }

  flush() {
    if (!this.size) return;
    const speech = this.levels.filter(l => l > QUIET).length >= 3;
    const piece = toWav(join(this.blocks));
    this.blocks = []; this.levels = []; this.size = 0;
    this.onpiece(piece, speech);
  }

  stop() {
    this.stream?.getTracks().forEach(t => { t.onended = null; t.stop(); });
    if (this.node) this.node.port.onmessage = null;
    this.ctx?.close();
    if (this.onpiece) this.flush();
  }
}

/** Splits an audio file into the same kind of pieces. */
export async function* splitFile(file) {
  const ctx = new AudioContext({ sampleRate: RATE });
  let audio;
  try { audio = await ctx.decodeAudioData(await file.arrayBuffer()); }
  catch { throw new Error('This file could not be read as audio. Try MP3, M4A, WAV or WebM.'); }
  finally { ctx.close(); }
  const chans = Array.from({ length: audio.numberOfChannels }, (_, i) => audio.getChannelData(i));
  const STEP = 2048, SPAN = 60 * RATE, LOOK = 10 * RATE;
  for (let at = 0; at < audio.length;) {
    let end = Math.min(at + SPAN, audio.length);
    if (end < audio.length) { // move the cut to the quietest spot in the last 10 seconds
      let best = Infinity, spot = end;
      for (let p = end - LOOK; p < end; p += STEP) { const l = rms(chans[0].subarray(p, p + STEP)); if (l < best) { best = l; spot = p + STEP / 2; } }
      end = spot;
    }
    const mono = new Float32Array(end - at);
    for (const c of chans) for (let i = 0; i < mono.length; i++) mono[i] += c[at + i] / chans.length;
    let loud = 0;
    for (let p = 0; p < mono.length; p += STEP) if (rms(mono.subarray(p, p + STEP)) > QUIET) loud++;
    yield { wav: toWav(mono), speech: loud >= 3, done: end / audio.length };
    at = end;
  }
}
