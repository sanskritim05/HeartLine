"use client";
import { useEffect, useRef, useState } from "react";
import { encodeWav, envelope, sliceMono } from "@/lib/wav";

type Decoded = { channels: Float32Array[]; sampleRate: number; duration: number; mono: Float32Array };

const WIDTH = 800;
const HEIGHT = 96;

/**
 * Choose an audio file and keep only the part with the read sentence.
 * A recorded phone call also contains the recording announcement, greetings and the
 * coordinator's voice; the analysis assumes the file holds only the reading.
 *
 * The browser decodes the file (m4a, mp3, wav...), the user picks start/end, and
 * `onChange` receives a trimmed mono WAV. If the browser can't decode the format,
 * `onChange` receives the original file unchanged (the worker converts it with ffmpeg).
 */
export function RecordingTrimmer({ id, onChange }: { id: string; onChange: (file: File | null) => void }) {
  const [decoded, setDecoded] = useState<Decoded | null>(null);
  const [start, setStart] = useState(0);
  const [end, setEnd] = useState(0);
  const [msg, setMsg] = useState("");
  const [playing, setPlaying] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const srcRef = useRef<AudioBufferSourceNode | null>(null);
  const bufRef = useRef<AudioBuffer | null>(null);
  const baseName = useRef("recording");

  function audioCtx() {
    ctxRef.current ??= new AudioContext();
    return ctxRef.current;
  }

  function emit(d: Decoded, s: number, e: number) {
    const wav = encodeWav(sliceMono(d.channels, d.sampleRate, s, e), d.sampleRate);
    onChange(new File([wav], `${baseName.current}-trimmed.wav`, { type: "audio/wav" }));
  }

  async function onFile(file: File | undefined) {
    stop();
    setDecoded(null);
    if (!file) return onChange(null);
    baseName.current = file.name.replace(/\.[^.]+$/, "").replace(/[^a-z0-9_-]/gi, "_") || "recording";
    setMsg("Opening…");
    try {
      const buf = await audioCtx().decodeAudioData(await file.arrayBuffer());
      const channels = Array.from({ length: buf.numberOfChannels }, (_, i) => buf.getChannelData(i));
      const d: Decoded = {
        channels,
        sampleRate: buf.sampleRate,
        duration: buf.duration,
        mono: sliceMono(channels, buf.sampleRate, 0, buf.duration),
      };
      bufRef.current = buf;
      setDecoded(d);
      setStart(0);
      setEnd(round(buf.duration));
      setMsg("");
      emit(d, 0, buf.duration);
    } catch {
      setMsg(
        "This browser can't open this file type for trimming, so it will be uploaded as is. " +
          "Make sure it contains only the read sentence (trim it first, e.g. in QuickTime: Edit → Trim).",
      );
      onChange(file);
    }
  }

  function update(s: number, e: number) {
    if (!decoded) return;
    const ns = clamp(round(s), 0, decoded.duration);
    const ne = clamp(round(e), ns, decoded.duration);
    setStart(ns);
    setEnd(ne);
    emit(decoded, ns, ne);
  }

  function play() {
    if (!bufRef.current || end <= start) return;
    stop();
    const src = audioCtx().createBufferSource();
    src.buffer = bufRef.current;
    src.connect(audioCtx().destination);
    src.onended = () => setPlaying(false);
    src.start(0, start, end - start);
    srcRef.current = src;
    setPlaying(true);
  }

  function stop() {
    srcRef.current?.stop();
    srcRef.current = null;
    setPlaying(false);
  }

  /** Click on the waveform moves whichever boundary is closer. */
  function onWaveClick(ev: React.MouseEvent<HTMLCanvasElement>) {
    if (!decoded) return;
    const rect = ev.currentTarget.getBoundingClientRect();
    const t = ((ev.clientX - rect.left) / rect.width) * decoded.duration;
    if (Math.abs(t - start) <= Math.abs(t - end)) update(t, end);
    else update(start, t);
  }

  useEffect(() => {
    const c = canvas.current;
    if (!c || !decoded) return;
    const g = c.getContext("2d");
    if (!g) return;
    g.clearRect(0, 0, WIDTH, HEIGHT);
    const x0 = (start / decoded.duration) * WIDTH;
    const x1 = (end / decoded.duration) * WIDTH;
    g.fillStyle = "#dbeafe";
    g.fillRect(x0, 0, x1 - x0, HEIGHT);
    const env = envelope(decoded.mono, WIDTH);
    const peak = Math.max(1e-6, ...env.map((p) => Math.max(-p.min, p.max)));
    env.forEach((p, x) => {
      g.fillStyle = x >= x0 && x <= x1 ? "#1757ac" : "#94a3b8";
      const top = HEIGHT / 2 - (p.max / peak) * (HEIGHT / 2 - 2);
      const bot = HEIGHT / 2 - (p.min / peak) * (HEIGHT / 2 - 2);
      g.fillRect(x, top, 1, Math.max(1, bot - top));
    });
    g.fillStyle = "#0f172a";
    g.fillRect(x0, 0, 2, HEIGHT);
    g.fillRect(x1 - 2, 0, 2, HEIGHT);
  }, [decoded, start, end]);

  useEffect(() => () => void ctxRef.current?.close(), []);

  const len = end - start;
  return (
    <div className="space-y-2">
      <input id={id} type="file" accept="audio/*,.m4a,.wav" className="field" onChange={(e) => onFile(e.target.files?.[0])} />
      {msg && <p className="text-sm text-slate-700" role="status">{msg}</p>}
      {decoded && (
        <div className="space-y-2 rounded-md border border-slate-300 p-3">
          <p className="text-sm text-slate-700">
            Keep only the volunteer reading the sentence. Click the waveform to move the nearer edge, or type the times.
            Use <strong>Play selection</strong> to check.
          </p>
          <canvas
            ref={canvas}
            width={WIDTH}
            height={HEIGHT}
            onClick={onWaveClick}
            className="h-24 w-full cursor-crosshair rounded bg-slate-50"
            role="img"
            aria-label={`Waveform, ${decoded.duration.toFixed(1)} seconds long. Selected ${start.toFixed(1)} to ${end.toFixed(1)} seconds.`}
          />
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="label" htmlFor={`${id}-start`}>Start (s)</label>
              <input id={`${id}-start`} type="number" step={0.1} min={0} max={decoded.duration} value={start}
                onChange={(e) => update(Number(e.target.value), end)} className="field w-28" />
            </div>
            <div>
              <label className="label" htmlFor={`${id}-end`}>End (s)</label>
              <input id={`${id}-end`} type="number" step={0.1} min={0} max={decoded.duration} value={end}
                onChange={(e) => update(start, Number(e.target.value))} className="field w-28" />
            </div>
            <button type="button" className="btn-secondary" onClick={playing ? stop : play} disabled={len <= 0}>
              {playing ? "Stop" : "▶ Play selection"}
            </button>
            <span className="text-sm text-slate-700">
              Keeping {len.toFixed(1)} s of {decoded.duration.toFixed(1)} s
            </span>
          </div>
          {(len > 12 || (len > 0 && len < 2)) && (
            <p className="text-sm font-semibold text-amber-800" role="alert">
              The sentence usually takes about 3–6 seconds. Check that the selection holds only the reading.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function round(x: number) {
  return Math.round(x * 10) / 10;
}
function clamp(x: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, x));
}
