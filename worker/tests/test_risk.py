"""Risk rules: keypad points, voice z-scores, persistence, cap, levels, safety behaviour."""

import pytest

from heartline_worker.baseline import BaselineStat
from heartline_worker.keypad import parse_digit
from heartline_worker.risk import assess, keypad_points, level_from_score, should_alert, voice_reason_text

NO = {"q1_breath": "no", "q2_swelling": "no", "q3_pillows": "no"}


def baseline(n=5):
    return {
        "mean_pause_s": BaselineStat("mean_pause_s", 0.40, 0.05, n),
        "pause_ratio": BaselineStat("pause_ratio", 0.10, 0.02, n),
        "speech_rate_wps": BaselineStat("speech_rate_wps", 3.0, 0.15, n),
        "mean_phrase_len_s": BaselineStat("mean_phrase_len_s", 1.9, 0.2, n),
    }


NORMAL = {"mean_pause_s": 0.41, "pause_ratio": 0.10, "speech_rate_wps": 3.0, "mean_phrase_len_s": 1.9}
BREATHLESS = {"mean_pause_s": 0.80, "pause_ratio": 0.30, "speech_rate_wps": 2.0, "mean_phrase_len_s": 1.0}
ALL4 = ["mean_pause_s", "pause_ratio", "speech_rate_wps", "mean_phrase_len_s"]


@pytest.mark.parametrize("score,level", [(0, "green"), (1.5, "green"), (2, "yellow"), (3.5, "yellow"),
                                         (4, "red"), (7, "red")])
def test_levels(score, level):
    assert level_from_score(score) == level


def test_keypad_points():
    pts, reasons = keypad_points({"q1_breath": "yes", "q2_swelling": "unsure", "q3_pillows": "yes"})
    assert pts == 2 + 0.5 + 1
    assert reasons[0].text == "Pressed YES for more short of breath"
    assert any("Not sure" in r.text for r in reasons)


def test_keypad_missing_answers_score_zero_but_are_noted():
    pts, reasons = keypad_points({})
    assert pts == 0
    assert len(reasons) == 3 and all(r.points == 0 for r in reasons)


def test_normal_call_is_green():
    a = assess(NO, NORMAL, True, baseline(), [])
    assert a.level == "green" and a.score == 0 and a.voice_flags == []


def test_q1_yes_alone_is_yellow():
    a = assess({**NO, "q1_breath": "yes"}, NORMAL, True, baseline(), [])
    assert a.level == "yellow" and a.score == 2


def test_all_yes_is_red():
    a = assess({"q1_breath": "yes", "q2_swelling": "yes", "q3_pillows": "yes"}, NORMAL, True, baseline(), [])
    assert a.level == "red" and a.score == 4


def test_first_day_voice_change_counts_half():
    a = assess(NO, BREATHLESS, True, baseline(), history_flags=[[], []])
    assert set(a.voice_flags) == set(ALL4)
    assert a.voice_score == pytest.approx(2.0)  # 4 features x 0.5
    assert a.level == "yellow"
    assert any("first day seen" in r.text for r in a.reasons)


def test_persistent_voice_change_counts_fully_and_is_capped():
    a = assess(NO, BREATHLESS, True, baseline(), history_flags=[ALL4, []])
    assert a.voice_score == pytest.approx(3.0)
    assert sum(r.points for r in a.reasons) == pytest.approx(a.score)
    assert a.level == "yellow"
    a2 = assess({**NO, "q1_breath": "yes"}, BREATHLESS, True, baseline(), history_flags=[[], ALL4])
    assert a2.level == "red" and a2.score == pytest.approx(5.0)


def test_persistence_only_looks_at_last_two_previous_calls():
    a = assess(NO, BREATHLESS, True, baseline(), history_flags=[[], [], ALL4])
    assert a.voice_score == pytest.approx(2.0)


def test_improvement_is_not_flagged():
    better = {"mean_pause_s": 0.10, "pause_ratio": 0.02, "speech_rate_wps": 4.0, "mean_phrase_len_s": 3.0}
    a = assess(NO, better, True, baseline(), [])
    assert a.level == "green" and a.voice_flags == []


def test_calibrating_line_has_no_voice_alerts():
    a = assess(NO, BREATHLESS, True, baseline(n=3), history_flags=[ALL4, ALL4])
    assert a.level == "calibrating"
    assert a.voice_score is None
    assert any("call 4 of 5" in r.text for r in a.reasons)


def test_keypad_still_counts_while_calibrating():
    a = assess({"q1_breath": "yes", "q2_swelling": "yes", "q3_pillows": "yes"}, NORMAL, True, baseline(n=1), [])
    assert a.level == "red"


def test_unusable_audio_not_scored_on_voice():
    a = assess(NO, BREATHLESS, False, baseline(), [ALL4], quality_reason="low_snr")
    assert a.level == "unusable" and a.score is None and not a.audio_usable
    assert any("low snr" in r.text for r in a.reasons)


def test_unusable_audio_keeps_keypad_yes():
    a = assess({**NO, "q1_breath": "yes"}, None, False, baseline(), [], quality_reason="no recording")
    assert a.level == "yellow"


def test_reason_text_percentages():
    assert voice_reason_text("mean_pause_s", 0.58, 0.40) == \
        "Pauses 45% longer than this patient's baseline on this phone"
    assert voice_reason_text("speech_rate_wps", 2.4, 3.0).startswith("Speaking 20% slower")
    assert "vs" in voice_reason_text("mean_pause_s", 0.45, 0.0)


def test_should_alert():
    assert should_alert("red", False)
    assert not should_alert("yellow", False)
    assert should_alert("yellow", True)
    assert not should_alert("calibrating", True)


@pytest.mark.parametrize("digit,parsed", [("1", "yes"), ("2", "no"), ("3", "unsure"), ("9", None),
                                          ("", None), (None, None), (" 1", "yes"), ("12", "yes")])
def test_keypad_parsing(digit, parsed):
    assert parse_digit(digit) == parsed
