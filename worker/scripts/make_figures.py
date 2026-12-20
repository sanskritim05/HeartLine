#!/usr/bin/env python
"""Publication figures and summary table for the 2-page brief (grayscale-friendly).

Reads the outputs of study_analysis.py and writes to --figdir (default figures/):
  fig1_reliability.png/.pdf     feature reliability heatmap (test-retest per phone, cross-phone)
  fig2_exertion.png/.pdf        paired rest -> exertion plots for HeartLine's 4 voice features
  fig3_alert_rates.png/.pdf     false alarms (normal day, phone switch) and exertion detection by baseline strategy
  table1_summary.csv/.md/.tex   one-row-per-feature summary table

If the input is simulated, every figure is watermarked "SIMULATED DATA".

Usage:
    python scripts/make_figures.py --study-out study_out --figdir figures [--upload]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from heartline_worker.config import SCORED_VOICE_FEATURES  # noqa: E402

CHANNELS = ["landline", "cell", "smartphone_local"]
CH_LABEL = {"landline": "Landline", "cell": "Cell", "smartphone_local": "Smartphone"}
FEAT_LABEL = {
    "speech_rate_wps": "Speech rate (words/s)",
    "articulation_rate": "Articulation rate (syll/s)",
    "mean_pause_s": "Mean pause (s)",
    "pause_count": "Pause count",
    "pause_ratio": "Pause ratio",
    "longest_pause_s": "Longest pause (s)",
    "mean_phrase_len_s": "Phrase length (s)",
    "voiced_ratio": "Voiced ratio",
}
SHORT = {"speech_rate_wps": "Speech rate", "articulation_rate": "Artic. rate", "mean_pause_s": "Mean pause",
         "pause_count": "Pause count", "pause_ratio": "Pause ratio", "longest_pause_s": "Longest pause",
         "mean_phrase_len_s": "Phrase length", "voiced_ratio": "Voiced ratio"}

plt.rcParams.update({
    "font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
    "legend.fontsize": 6.5, "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6,
    "pdf.fonttype": 42, "savefig.dpi": 300, "figure.dpi": 150,
})


def watermark(fig, simulated: bool) -> None:
    if simulated:
        fig.text(0.5, 0.5, "SIMULATED DATA", ha="center", va="center", rotation=25, fontsize=26,
                 color="0.5", alpha=0.18, weight="bold", zorder=100)
        fig.text(0.99, -0.06, "Simulated pipeline demonstration, not study results", ha="right", va="top",
                 fontsize=5.5, color="0.35")


def save(fig, figdir: Path, name: str) -> list[Path]:
    paths = [figdir / f"{name}.png", figdir / f"{name}.pdf"]
    for p in paths:
        fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    return paths


def fig_reliability(rel: pd.DataFrame, cross: pd.DataFrame, order: list[str], simulated: bool, figdir: Path):
    cols = ["Landline", "Cell", "Smart-\nphone", "Consis-\ntency", "Agree-\nment"]
    mat = np.full((len(order), len(cols)), np.nan)
    for i, f in enumerate(order):
        for j, c in enumerate(CHANNELS):
            m = rel[(rel.feature == f) & (rel.channel == c)]
            if not m.empty:
                mat[i, j] = m.icc.iloc[0]
        m = cross[cross.feature == f]
        if not m.empty:
            mat[i, 3], mat[i, 4] = m.icc_consistency.iloc[0], m.icc_agreement.iloc[0]
    fig, ax = plt.subplots(figsize=(3.5, 0.28 * len(order) + 0.9))
    im = ax.imshow(np.clip(mat, 0, 1), cmap="Greys", vmin=0, vmax=1, aspect="auto")
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            v = mat[i, j]
            ax.text(j, i, "–" if np.isnan(v) else f"{v:.2f}", ha="center", va="center", fontsize=6.3,
                    color="white" if (not np.isnan(v) and v > 0.6) else "black")
    ax.set_xticks(range(len(cols)), cols)
    ax.set_yticks(range(len(order)),
                  [("● " if f in SCORED_VOICE_FEATURES else "   ") + SHORT[f] for f in order])
    ax.axvline(2.5, color="white", lw=2)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cb.set_label("ICC", fontsize=6.5)
    cb.ax.tick_params(labelsize=6)
    ax.xaxis.tick_top()
    ax.text(1, -1.75, "Test-retest across days", ha="center", va="bottom", fontsize=6.5, weight="bold")
    ax.text(3.5, -1.75, "Across phones", ha="center", va="bottom", fontsize=6.5, weight="bold")
    ax.set_xlabel("ICC of rest sessions. ● = used by HeartLine", fontsize=6.5)
    watermark(fig, simulated)
    return save(fig, figdir, "fig1_reliability")


def fig_exertion(feat: pd.DataFrame, ex: pd.DataFrame, simulated: bool, figdir: Path):
    features = list(SCORED_VOICE_FEATURES)
    fig, axes = plt.subplots(1, len(features), figsize=(7.0, 1.9))
    ok = feat[feat.quality_ok.astype(bool)]
    for ax, f in zip(axes, features):
        for k, ch in enumerate(CHANNELS):
            sub = ok[ok.channel == ch]
            wide = sub.pivot_table(index=["participant_code", "session_day"], columns="state", values=f)
            per_p = wide.groupby(level=0).mean().dropna()
            x0, x1 = 3 * k, 3 * k + 1
            for _, r in per_p.iterrows():
                ax.plot([x0, x1], [r["rest"], r["exertion"]], color="0.65", lw=0.5, alpha=0.8)
            ax.plot([x0, x1], [per_p["rest"].mean(), per_p["exertion"].mean()], color="black", lw=1.6,
                    marker="o", ms=3.5)
            m = ex[(ex.feature == f) & (ex.channel == ch)]
            if not m.empty:
                ax.annotate(f"d={m.d_z.iloc[0]:+.1f}", xy=(x0 + 0.5, 1.0), xycoords=("data", "axes fraction"),
                            ha="center", va="bottom", fontsize=5.8)
        ax.set_xticks([0.5, 3.5, 6.5], [CH_LABEL[c] for c in CHANNELS])
        ax.set_xlim(-0.5, 7.5)
        ax.set_title(FEAT_LABEL[f], pad=9)
        ax.grid(axis="y", color="0.9", lw=0.5)
    fig.text(0.01, -0.04, "Each pair: rest (left) → after ~2 min stairs (right). Gray: participants (mean of days); "
             "black: group mean. d = paired Cohen's d.", fontsize=6)
    fig.tight_layout()
    watermark(fig, simulated)
    return save(fig, figdir, "fig2_exertion")


def fig_alert_rates(risk: pd.DataFrame, simulated: bool, figdir: Path):
    scen = [("normal_day", "Normal day\n(false alarm)"), ("phone_switch", "Phone switch\n(false alarm)"),
            ("exertion", "After exertion\n(detected)")]
    strat = [("per_line", "Per-phone baseline (HeartLine)", "0.15", ""),
             ("single", "Single baseline", "0.55", "////"),
             ("pooled", "Pooled across phones", "0.85", "....")]
    fig, ax = plt.subplots(figsize=(3.5, 2.2))
    w = 0.26
    for j, (sk, sl, color, hatch) in enumerate(strat):
        xs, ys, lo, hi = [], [], [], []
        for i, (ck, _) in enumerate(scen):
            m = risk[(risk.strategy == sk) & (risk.scenario == ck)]
            if m.empty:
                continue
            r = m.iloc[0]
            xs.append(i + (j - 1) * w)
            ys.append(100 * r.rate_sustained)
            lo.append(max(0.0, 100 * (r.rate_sustained - r.ci_low)))   # clip float rounding
            hi.append(max(0.0, 100 * (r.ci_high - r.rate_sustained)))
        ax.bar(xs, ys, w * 0.92, color=color, hatch=hatch, edgecolor="black", lw=0.5, label=sl)
        ax.errorbar(xs, ys, yerr=[lo, hi], fmt="none", ecolor="black", lw=0.6, capsize=1.5)
        for x, y, h in zip(xs, ys, hi):
            ax.text(x, y + h + 1.5, f"{y:.0f}", ha="center", va="bottom", fontsize=5.5)
    ax.set_xticks(range(len(scen)), [s[1] for s in scen])
    ax.set_ylabel("Calls flagged yellow/red (%)")
    ax.set_ylim(0, 118)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.legend(frameon=False, loc="upper left", ncol=1, bbox_to_anchor=(0, 1.0))
    ax.set_title("Voice-only alerts by baseline strategy (95% CI)", loc="left")
    watermark(fig, simulated)
    return save(fig, figdir, "fig3_alert_rates")


def table_summary(rank: pd.DataFrame, rel: pd.DataFrame, figdir: Path, simulated: bool) -> list[Path]:
    rows = []
    for _, r in rank.iterrows():
        rr = rel[rel.feature == r.feature]
        rows.append({
            "Feature": FEAT_LABEL[r.feature],
            "Used": "yes" if r.used_by_heartline else "",
            "Retest ICC (range over phones)": f"{rr.icc.min():.2f}–{rr.icc.max():.2f}",
            "Cross-phone ICC (C / A)": f"{r.cross_icc_consistency:.2f} / {r.cross_icc_agreement:.2f}",
            "Exertion d (min over phones)": f"{r.exertion_d_min:.1f}",
            "Shift (daily SDs)": f"{r.shift_daily_sd:.1f}",
            "Meets criteria": "yes" if r.meets_criteria else "no",
        })
    t = pd.DataFrame(rows)
    note = ("Criteria: retest ICC ≥ 0.5, cross-phone consistency ICC ≥ 0.5, exertion d ≥ 0.8 on every phone, "
            "same direction on every phone. Shift = median exertion change in units of each person's "
            "day-to-day SD at rest (floored as in HeartLine), i.e. the size of the z-score it produces.")
    if simulated:
        note = "SIMULATED DATA (pipeline demonstration, not results). " + note
    paths = [figdir / "table1_summary.csv", figdir / "table1_summary.md", figdir / "table1_summary.tex"]
    t.to_csv(paths[0], index=False)
    paths[1].write_text(_to_markdown(t) + f"\n\n{note}\n")
    paths[2].write_text(_to_latex(t) + f"\n% {note}\n")
    return paths


def _to_latex(df: pd.DataFrame) -> str:
    """Minimal booktabs table (avoids pandas' jinja2 dependency)."""
    esc = lambda v: str(v).replace("&", r"\&").replace("%", r"\%").replace("_", r"\_").replace("≥", r"$\geq$")  # noqa: E731
    lines = [r"\begin{tabular}{" + "l" * len(df.columns) + "}", r"\toprule",
             " & ".join(esc(c) for c in df.columns) + r" \\", r"\midrule"]
    lines += [" & ".join(esc(v) for v in row) + r" \\" for row in df.to_numpy()]
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines)


def _to_markdown(df: pd.DataFrame) -> str:
    head = "| " + " | ".join(df.columns) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    body = ["| " + " | ".join(str(v) for v in row) + " |" for row in df.to_numpy()]
    return "\n".join([head, sep, *body])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--study-out", type=Path, default=Path("study_out"))
    ap.add_argument("--figdir", type=Path, default=Path("figures"))
    ap.add_argument("--upload", action="store_true", help="upload outputs to the Supabase 'study' bucket")
    args = ap.parse_args()
    args.figdir.mkdir(parents=True, exist_ok=True)
    d = args.study_out
    summary = json.loads((d / "summary.json").read_text())
    simulated = bool(summary.get("simulated"))
    rel, cross, ex = pd.read_csv(d / "reliability.csv"), pd.read_csv(d / "cross_channel.csv"), pd.read_csv(d / "exertion.csv")
    rank, risk, feat = pd.read_csv(d / "ranking.csv"), pd.read_csv(d / "risk_check.csv"), pd.read_csv(d / "features.csv")

    order = rank.feature.tolist()
    out: list[Path] = []
    out += fig_reliability(rel, cross, order, simulated, args.figdir)
    out += fig_exertion(feat, ex, simulated, args.figdir)
    out += fig_alert_rates(risk, simulated, args.figdir)
    out += table_summary(rank, rel, args.figdir, simulated)
    for p in out:
        print(f"wrote {p}")

    if args.upload:
        from heartline_worker.config import get_settings
        from heartline_worker.db import SupabaseRepo

        settings = get_settings()
        repo = SupabaseRepo(settings)
        types = {".png": "image/png", ".pdf": "application/pdf", ".csv": "text/csv", ".md": "text/markdown",
                 ".tex": "text/plain"}
        for p in out:
            repo.upload_file(settings.study_bucket, f"figures/{p.name}", p.read_bytes(), types[p.suffix])
        print(f"uploaded {len(out)} files to Supabase storage bucket '{settings.study_bucket}/figures'")


if __name__ == "__main__":
    main()
