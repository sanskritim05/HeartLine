"use client";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

/** Categorical slots in fixed order (one per phone line). Never cycled by rank. */
export const LINE_COLORS = ["#257de0", "#f47230", "#00b894"];

export interface FeaturePoint {
  t: number;            // epoch ms
  lineIndex: number;
  value: number;
  mean: number | null;  // baseline used for this call (null while calibrating)
  stdEff: number | null;
  z: number | null;
  deviated: boolean;
}

interface Props {
  title: string;
  unit: string;
  worse: "up" | "down";
  digits: number;
  lines: string[];      // labels, index = lineIndex
  points: FeaturePoint[];
}

const fmtDate = (t: number) => new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });

export function FeatureChart({ title, unit, worse, digits, lines, points }: Props) {
  const rows = points
    .slice()
    .sort((a, b) => a.t - b.t)
    .map((p) => {
      const row: Record<string, unknown> = { t: p.t, _p: p };
      row[`v${p.lineIndex}`] = p.value;
      if (p.mean !== null && p.stdEff !== null) {
        row[`b${p.lineIndex}`] = [p.mean - 2 * p.stdEff, p.mean + 2 * p.stdEff];
      }
      return row;
    });
  const usedLines = lines.map((_, i) => i).filter((i) => points.some((p) => p.lineIndex === i));

  return (
    <figure className="card">
      <figcaption className="mb-1 flex items-baseline justify-between gap-2">
        <span className="font-semibold">
          {title} {unit && <span className="font-normal text-slate-600">({unit})</span>}
        </span>
        <span className="text-xs text-slate-600">concerning if it goes {worse}</span>
      </figcaption>
      {points.length === 0 ? (
        <p className="py-8 text-center text-sm text-slate-600">No usable recordings yet.</p>
      ) : (
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="#e5e7eb" vertical={false} />
              <XAxis
                dataKey="t"
                type="number"
                scale="time"
                domain={["dataMin", "dataMax"]}
                tickFormatter={fmtDate}
                tick={{ fontSize: 12, fill: "#4b5563" }}
                stroke="#9ca3af"
              />
              <YAxis
                tick={{ fontSize: 12, fill: "#4b5563" }}
                stroke="#9ca3af"
                width={44}
                tickFormatter={(v: number) => v.toFixed(digits)}
                domain={["auto", "auto"]}
              />
              <Tooltip content={<ChartTooltip lines={lines} digits={digits} unit={unit} />} cursor={{ stroke: "#6b7280" }} />
              <Legend wrapperStyle={{ fontSize: 12, color: "#111827" }} />
              {usedLines.map((i) => (
                <Area
                  key={`b${i}`}
                  dataKey={`b${i}`}
                  name={`${lines[i]} baseline ±2σ`}
                  stroke="none"
                  fill={LINE_COLORS[i % LINE_COLORS.length]}
                  fillOpacity={0.14}
                  connectNulls
                  isAnimationActive={false}
                  legendType="square"
                  activeDot={false}
                />
              ))}
              {usedLines.map((i) => (
                <Line
                  key={`v${i}`}
                  dataKey={`v${i}`}
                  name={lines[i]}
                  stroke={LINE_COLORS[i % LINE_COLORS.length]}
                  strokeWidth={2}
                  connectNulls
                  isAnimationActive={false}
                  dot={(props) => <Dot {...props} color={LINE_COLORS[i % LINE_COLORS.length]} />}
                  activeDot={{ r: 6 }}
                />
              ))}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="mt-1 text-xs text-slate-600">
        Shaded band = this patient&apos;s baseline on that phone (mean ± 2σ). Large dark-ringed dot = outside the
        band in the concerning direction. No band while a line is calibrating.
      </p>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer font-semibold text-slate-800">Show data table</summary>
        <table className="data mt-2">
          <thead>
            <tr>
              <th>Date</th>
              <th>Phone line</th>
              <th>Value</th>
              <th>Baseline (mean ± 2σ)</th>
              <th>z</th>
            </tr>
          </thead>
          <tbody>
            {points
              .slice()
              .sort((a, b) => b.t - a.t)
              .map((p) => (
                <tr key={`${p.t}-${p.lineIndex}`}>
                  <td>{new Date(p.t).toLocaleString()}</td>
                  <td>{lines[p.lineIndex]}</td>
                  <td>
                    {p.value.toFixed(digits)}
                    {p.deviated && <strong> (outside band)</strong>}
                  </td>
                  <td>
                    {p.mean !== null && p.stdEff !== null
                      ? `${p.mean.toFixed(digits)} ± ${(2 * p.stdEff).toFixed(digits)}`
                      : "calibrating"}
                  </td>
                  <td>{p.z !== null ? p.z.toFixed(1) : "–"}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function Dot(props: any) {
  const { cx, cy, payload, color, value } = props;
  if (cx == null || cy == null || value == null) return <g />;
  const p = payload?._p as FeaturePoint | undefined;
  if (p?.deviated) {
    return <circle cx={cx} cy={cy} r={6} fill={color} stroke="#111827" strokeWidth={2.5} />;
  }
  return <circle cx={cx} cy={cy} r={4} fill={color} stroke="#ffffff" strokeWidth={2} />;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function ChartTooltip({ active, payload, lines, digits, unit }: any) {
  if (!active || !payload?.length) return null;
  const p = payload[0]?.payload?._p as FeaturePoint | undefined;
  if (!p) return null;
  return (
    <div className="rounded-md border border-slate-300 bg-white p-2 text-xs shadow">
      <div className="font-semibold">{new Date(p.t).toLocaleString()}</div>
      <div>{lines[p.lineIndex]}</div>
      <div>
        Value: <strong>{p.value.toFixed(digits)}</strong> {unit}
      </div>
      {p.mean !== null && p.stdEff !== null ? (
        <>
          <div>
            Baseline: {p.mean.toFixed(digits)} ± {(2 * p.stdEff).toFixed(digits)}
          </div>
          <div>z = {p.z?.toFixed(1)}{p.deviated ? " (outside band)" : ""}</div>
        </>
      ) : (
        <div>Calibrating on this phone</div>
      )}
    </div>
  );
}
