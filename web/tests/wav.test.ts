import { describe, expect, it } from "vitest";
import { encodeWav, envelope, sliceMono } from "../lib/wav";

describe("sliceMono", () => {
  const sr = 10;
  const left = Float32Array.from({ length: 50 }, (_, i) => i / 100);
  const right = Float32Array.from({ length: 50 }, () => 0);

  it("cuts the requested window and mixes to mono", () => {
    const out = sliceMono([left, right], sr, 1, 2);
    expect(out.length).toBe(10);
    expect(out[0]).toBeCloseTo(0.05); // (0.10 + 0) / 2
    expect(out[9]).toBeCloseTo(0.095);
  });

  it("clamps times outside the audio", () => {
    expect(sliceMono([left], sr, -3, 99).length).toBe(50);
    expect(sliceMono([left], sr, 4, 2).length).toBe(0);
  });
});

describe("encodeWav", () => {
  it("writes a valid 16-bit mono PCM header and clipped samples", () => {
    const buf = encodeWav(Float32Array.from([0, 1, -1, 2]), 8000);
    const v = new DataView(buf);
    const tag = (o: number) => String.fromCharCode(...new Uint8Array(buf, o, 4));
    expect(tag(0)).toBe("RIFF");
    expect(tag(8)).toBe("WAVE");
    expect(tag(36)).toBe("data");
    expect(v.getUint16(22, true)).toBe(1);
    expect(v.getUint32(24, true)).toBe(8000);
    expect(v.getUint32(40, true)).toBe(8);
    expect(buf.byteLength).toBe(52);
    expect([0, 1, 2, 3].map((i) => v.getInt16(44 + i * 2, true))).toEqual([0, 32767, -32768, 32767]);
  });
});

describe("envelope", () => {
  it("returns one min/max pair per column", () => {
    const env = envelope(Float32Array.from([0.25, -0.5, 0.375, 0.75]), 2); // exact in float32
    expect(env).toEqual([
      { min: -0.5, max: 0.25 },
      { min: 0, max: 0.75 },
    ]);
  });
});
