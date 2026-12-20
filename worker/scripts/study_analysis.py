#!/usr/bin/env python
"""Volunteer validation study analysis.

Inputs (one of):
  --sessions CSV     session log with a wav_path column (relative to the CSV); features are extracted here
  --features CSV     already-extracted features (one row per session)
  --from-supabase    study_sessions joined with speech_features from the HeartLine database

Required columns: participant_code, session_day, channel (landline|cell|smartphone_local), state (rest|exertion).

Outputs (--out, default study_out/):
  features.csv        one row per session
  reliability.csv     test-retest ICC per feature x channel (rest sessions across days)
  cross_channel.csv   cross-channel ICC(A,1)/ICC(C,1) + Bland-Altman per channel pair
  exertion.csv        rest vs exertion per feature x channel: means, paired d_z, Wilcoxon p
  ranking.csv         feature ranking: stable across phones/days AND sensitive to breathlessness
  risk_check.csv      voice-only alert rates: per-line vs single vs pooled baselines
  summary.json        headline numbers (+ 'simulated' flag)

Healthy volunteers after stair climbing are a PROXY for breathlessness, not heart failure decompensation.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from heartline_worker.audio_features import extract_from_file  # noqa: E402
from heartline_worker.baseline import Baseline, apply_update, std_floor  # noqa: E402
from heartline_worker.config import BASELINE, BASELINE_FEATURES, RISK, SCORED_VOICE_FEATURES  # noqa: E402
from heartline_worker.risk import assess  # noqa: E402
from heartline_worker.study_stats import bland_altman, icc_ci, icc_label, paired_effect  # noqa: E402

log = logging.getLogger("study_analysis")
CHANNELS = ["landline", "cell", "smartphone_local"]
CHANNEL_LABEL = {"landline": "Landline", "cell": "Cell", "smartphone_local": "Smartphone"}
FEATURES = list(BASELINE_FEATURES)
# Direction in which a change is concerning (+1 up, -1 down) for every candidate feature.
CONCERN = {**SCORED_VOICE_FEATURES, "articulation_rate": -1, "pause_count": +1,
           "longest_pause_s": +1, "voiced_ratio": -1}
NO_KEYS = {"q1_breath": "no", "q2_swelling": "no", "q3_pillows": "no"}


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load_from_sessions_csv(path: Path, vad: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    rows = []
    for _, r in df.iterrows():
        if pd.isna(r.get("wav_path")) or not str(r.get("wav_path")).strip():
            log.warning("row %s d%s %s %s has no wav_path; skipped (use --from-supabase for logged calls)",
                        r.get("participant_code"), r.get("session_day"), r.get("channel"), r.get("state"))
            continue
        wav = (path.parent / str(r["wav_path"])).resolve()
        f = extract_from_file(wav, vad_method=vad)
        rows.append({**r.to_dict(), **f.to_dict()})
    log.info("extracted features for %d sessions", len(rows))
    return pd.DataFrame(rows)


def load_from_supabase() -> pd.DataFrame:
    from heartline_worker.config import get_settings
    from heartline_worker.db import SupabaseRepo

    repo = SupabaseRepo(get_settings())
    res = (repo.t("study_sessions")
           .select("participant_code,session_day,channel,state,notes,device,secs_after_exertion,"
                   "borg_breathlessness,calls(speech_features(*))").execute())
    rows = []
    for r in res.data or []:
        sf = (r.get("calls") or {}).get("speech_features")
        sf = sf[0] if isinstance(sf, list) and sf else sf
        if not sf:
            log.warning("session %s d%s %s %s has no features yet; skipped",
                        r["participant_code"], r["session_day"], r["channel"], r["state"])
            continue
        keys = ("participant_code", "session_day", "channel", "state", "notes", "device",
                "secs_after_exertion", "borg_breathlessness")
        rows.append({k: r.get(k) for k in keys}
                    | {k: v for k, v in sf.items() if k != "call_id"} | {"source": "volunteer"})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Analyses
# ---------------------------------------------------------------------------

def reliability(df: pd.DataFrame) -> pd.DataFrame:
    """Test-retest ICC(A,1) across days, rest sessions, within each channel."""
    out = []
    rest = df[df.state == "rest"]
    for ch in CHANNELS:
        sub = rest[rest.channel == ch]
        for f in FEATURES:
            wide = sub.pivot_table(index="participant_code", columns="session_day", values=f).dropna()
            if wide.shape[0] < 3 or wide.shape[1] < 2:
                continue
            r = icc_ci(wide.to_numpy(), "A1")
            out.append({"feature": f, "channel": ch, "icc": r.icc, "ci_low": r.lo, "ci_high": r.hi,
                        "n_participants": r.n, "n_days": r.k, "label": icc_label(r.icc)})
    return pd.DataFrame(out)


def cross_channel(df: pd.DataFrame) -> pd.DataFrame:
    """Agreement between channels on participant-level rest means."""
    rest = df[df.state == "rest"]
    out = []
    for f in FEATURES:
        wide = rest.pivot_table(index="participant_code", columns="channel", values=f, aggfunc="mean")
        wide = wide[[c for c in CHANNELS if c in wide.columns]].dropna()
        if wide.shape[0] < 3 or wide.shape[1] < 2:
            continue
        a1 = icc_ci(wide.to_numpy(), "A1")
        c1 = icc_ci(wide.to_numpy(), "C1")
        row = {"feature": f, "icc_agreement": a1.icc, "icc_agreement_low": a1.lo, "icc_agreement_high": a1.hi,
               "icc_consistency": c1.icc, "icc_consistency_low": c1.lo, "icc_consistency_high": c1.hi,
               "n_participants": a1.n}
        for x, y in [("landline", "smartphone_local"), ("cell", "smartphone_local"), ("landline", "cell")]:
            if x in wide and y in wide:
                ba = bland_altman(wide[x].to_numpy(), wide[y].to_numpy())
                mean = wide[[x, y]].to_numpy().mean()
                row[f"ba_bias_{x}_vs_{y}"] = ba.bias
                row[f"ba_loa_halfwidth_{x}_vs_{y}"] = ba.loa_high - ba.bias
                row[f"ba_bias_pct_{x}_vs_{y}"] = 100 * ba.bias / mean if mean else np.nan
        out.append(row)
    return pd.DataFrame(out)


def exertion(df: pd.DataFrame) -> pd.DataFrame:
    """Rest vs exertion: per participant, average over days of the same-day paired values."""
    out = []
    for ch in CHANNELS:
        sub = df[df.channel == ch]
        for f in FEATURES:
            wide = sub.pivot_table(index=["participant_code", "session_day"], columns="state", values=f).dropna()
            if "rest" not in wide or "exertion" not in wide:
                continue
            per_p = wide.groupby(level=0).mean()
            if len(per_p) < 3:
                continue
            e = paired_effect(per_p["rest"].to_numpy(), per_p["exertion"].to_numpy())
            # change in units of each person's own day-to-day SD at rest (what a z-score sees)
            # (std floored exactly as the production z-score does)
            rest_grp = sub[sub.state == "rest"].groupby("participant_code")[f]
            rest_sd = rest_grp.std(ddof=1).reindex(per_p.index)
            floors = rest_grp.mean().reindex(per_p.index).map(lambda m: std_floor(f, m))
            shift = ((per_p["exertion"] - per_p["rest"]) / np.maximum(rest_sd, floors)).dropna()
            out.append({"feature": f, "channel": ch, "n_participants": e.n, "mean_rest": e.mean_a,
                        "mean_exertion": e.mean_b, "mean_diff": e.mean_diff,
                        "pct_change": 100 * e.mean_diff / e.mean_a if e.mean_a else np.nan,
                        "d_z": e.d_z, "d_concerning": CONCERN[f] * e.d_z, "wilcoxon_p": e.wilcoxon_p,
                        "median_shift_daily_sd": CONCERN[f] * float(shift.median()) if len(shift) else np.nan})
    return pd.DataFrame(out)


def ranking(rel: pd.DataFrame, cross: pd.DataFrame, ex: pd.DataFrame) -> pd.DataFrame:
    """Features that are stable across days and phones but move with breathlessness."""
    rows = []
    for f in FEATURES:
        r = rel[rel.feature == f]
        c = cross[cross.feature == f]
        e = ex[ex.feature == f]
        if r.empty or e.empty:
            continue
        d = e["d_concerning"].to_numpy()
        rows.append({
            "feature": f,
            "used_by_heartline": f in SCORED_VOICE_FEATURES,
            "retest_icc_mean": r["icc"].mean(),
            "retest_icc_min": r["icc"].min(),
            "cross_icc_consistency": c["icc_consistency"].iloc[0] if not c.empty else np.nan,
            "cross_icc_agreement": c["icc_agreement"].iloc[0] if not c.empty else np.nan,
            "exertion_d_mean": float(np.nanmean(d)),
            "exertion_d_min": float(np.nanmin(d)),
            "direction_consistent": bool(np.all(d > 0)),
            "shift_daily_sd": float(np.nanmean(e["median_shift_daily_sd"])),
        })
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["meets_criteria"] = ((out.retest_icc_mean >= 0.5) & (out.cross_icc_consistency >= 0.5)
                             & (out.exertion_d_min >= 0.8) & out.direction_consistent)
    return out.sort_values(["meets_criteria", "shift_daily_sd"], ascending=[False, False]).reset_index(drop=True)


def _baseline(rows: pd.DataFrame) -> Baseline:
    bl: Baseline = {}
    for _, r in rows.iterrows():
        bl, _ = apply_update(bl, {f: float(r[f]) for f in FEATURES}, "calibrating")
    # Study evaluation: fewer calls than production calibration exist, so relax the minimum
    # (std floors still apply). Documented in the README.
    return {k: replace(v, n=max(v.n, BASELINE.calibration_calls)) for k, v in bl.items()}


def _voice_flag(bl: Baseline, row: pd.Series) -> tuple[bool, bool, int]:
    feats = {f: float(row[f]) for f in FEATURES}
    sustained = assess(NO_KEYS, feats, True, bl, [list(SCORED_VOICE_FEATURES)])
    single = assess(NO_KEYS, feats, True, bl, [])
    return sustained.level in ("yellow", "red"), single.level in ("yellow", "red"), len(sustained.voice_flags)


def risk_check(df: pd.DataFrame) -> pd.DataFrame:
    """Voice-only alert rates (keypad held at 'no') under three baseline strategies.

    For each participant and held-out day d, baselines use only the OTHER days' rest sessions.
      per-line  baseline from the same channel; a new phone starts calibration (no voice alerts)
      single    one baseline from the channel used on other days; a phone switch is compared to it
      pooled    one baseline from all channels' rest sessions
    'sustained' assumes the change persisted (full voice points); 'single_day' applies persistence.
    """
    ok = df[df.quality_ok.astype(bool)]
    recs: list[dict] = []

    def add(strategy, scenario, row, bl):
        s, one, nf = _voice_flag(bl, row)
        recs.append({"strategy": strategy, "scenario": scenario, "flag_sustained": s, "flag_single_day": one,
                     "n_flags": nf, "participant_code": row.participant_code})

    for p, pdf in ok.groupby("participant_code"):
        for d in sorted(pdf.session_day.unique()):
            other_rest = pdf[(pdf.session_day != d) & (pdf.state == "rest")]
            today = pdf[pdf.session_day == d]
            if other_rest.empty:
                continue
            pooled = _baseline(other_rest)
            for ch in CHANNELS:
                base_rows = other_rest[other_rest.channel == ch]
                if len(base_rows) < 2:
                    continue
                bl = _baseline(base_rows)
                for _, r in today[(today.channel == ch)].iterrows():
                    scen = "normal_day" if r.state == "rest" else "exertion"
                    add("per_line", scen, r, bl)
                    add("single", scen, r, bl)
                for _, r in today[(today.channel != ch) & (today.state == "rest")].iterrows():
                    add("single", "phone_switch", r, bl)
                    recs.append({"strategy": "per_line", "scenario": "phone_switch", "flag_sustained": False,
                                 "flag_single_day": False, "n_flags": 0, "participant_code": p})
            for _, r in today.iterrows():
                add("pooled", "normal_day" if r.state == "rest" else "exertion", r, pooled)
                if r.state == "rest":
                    add("pooled", "phone_switch", r, pooled)
    raw = pd.DataFrame(recs)
    if raw.empty:
        return raw
    g = raw.groupby(["strategy", "scenario"])
    out = g.agg(n=("flag_sustained", "size"), flagged_sustained=("flag_sustained", "sum"),
                flagged_single_day=("flag_single_day", "sum"), mean_flags=("n_flags", "mean"),
                n_participants=("participant_code", "nunique")).reset_index()
    out["rate_sustained"] = out.flagged_sustained / out.n
    out["rate_single_day"] = out.flagged_single_day / out.n
    out["ci_low"], out["ci_high"] = zip(*[_wilson(k, n) for k, n in zip(out.flagged_sustained, out.n)])
    return out


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    den = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / den
    return (max(0.0, c - h), min(1.0, c + h))


# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--sessions", type=Path)
    src.add_argument("--features", type=Path)
    src.add_argument("--from-supabase", action="store_true")
    ap.add_argument("--out", type=Path, default=Path("study_out"))
    ap.add_argument("--vad", default="auto", choices=["auto", "webrtc", "energy"])
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args.out.mkdir(parents=True, exist_ok=True)

    if args.sessions:
        df = load_from_sessions_csv(args.sessions, args.vad)
    elif args.features:
        df = pd.read_csv(args.features)
    else:
        df = load_from_supabase()
    if df.empty:
        sys.exit("no sessions with features found")
    if "source" not in df:
        df["source"] = "volunteer"
    if "quality_ok" not in df:
        df["quality_ok"] = True
    simulated = bool((df["source"] == "simulated").any())
    df.to_csv(args.out / "features.csv", index=False)

    n_unusable = int((~df.quality_ok.astype(bool)).sum())
    usable = df[df.quality_ok.astype(bool)]
    rel, cross, ex = reliability(usable), cross_channel(usable), exertion(usable)
    rank = ranking(rel, cross, ex)
    risk = risk_check(df)
    for name, t in [("reliability", rel), ("cross_channel", cross), ("exertion", ex), ("ranking", rank),
                    ("risk_check", risk)]:
        t.to_csv(args.out / f"{name}.csv", index=False)

    manipulation = None
    if "borg_breathlessness" in df and df.borg_breathlessness.notna().any():
        b = df.dropna(subset=["borg_breathlessness"]).pivot_table(
            index="participant_code", columns="state", values="borg_breathlessness").dropna()
        if {"rest", "exertion"} <= set(b.columns) and len(b) >= 3:
            e = paired_effect(b["rest"].to_numpy(), b["exertion"].to_numpy())
            manipulation = {"borg_rest_mean": round(e.mean_a, 2), "borg_exertion_mean": round(e.mean_b, 2),
                            "d_z": round(e.d_z, 2), "wilcoxon_p": e.wilcoxon_p, "n": e.n}
    secs = (df.loc[df.state == "exertion", "secs_after_exertion"].dropna()
            if "secs_after_exertion" in df else pd.Series(dtype=float))

    def rate(strategy, scenario):
        m = risk[(risk.strategy == strategy) & (risk.scenario == scenario)]
        return None if m.empty else round(float(m.rate_sustained.iloc[0]), 3)

    summary = {
        "simulated": simulated,
        "n_participants": int(df.participant_code.nunique()),
        "n_sessions": int(len(df)),
        "n_unusable": n_unusable,
        "days": int(df.session_day.nunique()),
        "features_meeting_criteria": rank[rank.meets_criteria].feature.tolist() if not rank.empty else [],
        "false_alarm_normal_day_per_line": rate("per_line", "normal_day"),
        "false_alarm_phone_switch_single": rate("single", "phone_switch"),
        "false_alarm_phone_switch_pooled": rate("pooled", "phone_switch"),
        "exertion_detect_per_line": rate("per_line", "exertion"),
        "exertion_detect_pooled": rate("pooled", "exertion"),
        "manipulation_check_borg": manipulation,
        "median_secs_after_exertion": float(secs.median()) if len(secs) else None,
        "note": "Healthy volunteers after stair climbing are a proxy for breathlessness, not HF decompensation.",
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))

    banner = "*** SIMULATED DATA: pipeline demonstration only, not study results ***\n" if simulated else ""
    print(f"\n{banner}Sessions: {summary['n_sessions']} ({summary['n_participants']} participants, "
          f"{summary['days']} days, {n_unusable} unusable)")
    print("\nFeature ranking:")
    if not rank.empty:
        print(rank[["feature", "used_by_heartline", "retest_icc_mean", "cross_icc_consistency",
                    "cross_icc_agreement", "exertion_d_min", "shift_daily_sd", "meets_criteria"]]
              .round(2).to_string(index=False))
    print("\nVoice-only alert rates (sustained change assumed):")
    print(risk[["strategy", "scenario", "n", "rate_sustained", "rate_single_day"]].round(3).to_string(index=False))
    print(f"\noutputs written to {args.out}/")


if __name__ == "__main__":
    main()
