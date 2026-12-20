/**
 * Small, dependency-free audio helpers used to trim a recording in the browser
 * before upload (e.g. keep only the read sentence from a recorded phone call).
 */

/** Mix channels to mono and cut [startS, endS). Times are clamped to the audio. */
export function sliceMono(channels: Float32Array[], sampleRate: number, startS: number, endS: number): Float32Array {
  const len = channels[0]?.length ?? 0;
  const a = Math.max(0, Math.min(len, Math.round(startS * sampleRate)));
  const b = Math.max(a, Math.min(len, Math.round(endS * sampleRate)));
  const out = new Float32Array(b - a);
  if (channels.length === 0) return out;
  for (const ch of channels) {
    for (let i = a; i < b; i++) out[i - a] += ch[i];
  }
  if (channels.length > 1) for (let i = 0; i < out.length; i++) out[i] /= channels.length;
  return out;
}

/** Encode mono float samples (-1..1) as a 16-bit PCM WAV file. */
export function encodeWav(samples: Float32Array, sampleRate: number): ArrayBuffer {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o: number, s: string) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF");
  v.setUint32(4, 36 + samples.length * 2, true);
  str(8, "WAVE");
  str(12, "fmt ");
  v.setUint32(16, 16, true); // PCM chunk size
  v.setUint16(20, 1, true); // PCM
  v.setUint16(22, 1, true); // mono
  v.setUint32(24, sampleRate, true);
  v.setUint32(28, sampleRate * 2, true); // byte rate
  v.setUint16(32, 2, true); // block align
  v.setUint16(34, 16, true); // bits per sample
  str(36, "data");
  v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return buf;
}

/** Min/max envelope with `columns` buckets, for drawing a waveform. */
export function envelope(samples: Float32Array, columns: number): { min: number; max: number }[] {
  const out: { min: number; max: number }[] = [];
  const step = samples.length / Math.max(1, columns);
  for (let c = 0; c < columns; c++) {
    let lo = 0;
    let hi = 0;
    const end = Math.min(samples.length, Math.floor((c + 1) * step));
    for (let i = Math.floor(c * step); i < end; i++) {
      if (samples[i] < lo) lo = samples[i];
      if (samples[i] > hi) hi = samples[i];
    }
    out.push({ min: lo, max: hi });
  }
  return out;
}
