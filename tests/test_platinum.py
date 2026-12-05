"""Contrôles Platinum sur données entièrement fictives, sans corpus ni modèle."""

import copy
import json

import pytest

from evaluation.platinum import calibration_audit, make_schedule, study_summary


def calibration_rows():
    return [
        {
            "id": f"fake-{split}-{i}",
            "article_id": f"article-{split}-{i}",
            "split": split,
            "configuration": "FAKE-CONFIG",
            "uncertainty": str(u),
            "reference": "VRAI",
            "prediction": "VRAI" if i < 2 else "FAUX",
        }
        for split in ("dev", "test")
        for i, u in enumerate((0.1, 0.3, 0.7, 0.9))
    ]


def test_calibrator_never_fits_test_labels():
    rows = calibration_rows()
    first = calibration_audit(rows, repetitions=20)
    for row in rows:
        if row["split"] == "test":
            row["prediction"] = "FAUX" if row["prediction"] == "VRAI" else "VRAI"
    second = calibration_audit(rows, repetitions=20)
    assert first["fit"] == second["fit"]
    assert first["calibrated_test"]["brier"] == 0
    assert second["calibrated_test"]["brier"] == 1
    assert first["bootstrap"]["unit"] == "article"
    assert first["n_test_articles"] == 4
    assert "fake-test" not in json.dumps(first)


@pytest.mark.parametrize("defect", ["article", "duplicate", "config", "nan", "label", "single"])
def test_calibration_rejects_invalid_protocol(defect):
    rows = calibration_rows()
    if defect == "article":
        rows[-1]["article_id"] = rows[0]["article_id"]
    elif defect == "duplicate":
        rows[-1]["id"] = rows[0]["id"]
    elif defect == "config":
        rows[-1]["configuration"] = "other"
    elif defect == "nan":
        rows[-1]["uncertainty"] = "nan"
    elif defect == "label":
        rows[-1]["prediction"] = "unknown"
    else:
        for row in rows[:4]:
            row["prediction"] = "VRAI"
    with pytest.raises(ValueError):
        calibration_audit(rows, repetitions=10)


def test_abstention_is_compared_to_reference_and_clipping_is_counted():
    rows = calibration_rows()
    rows[-1].update(reference="PREUVES_INSUFFISANTES", prediction="PREUVES_INSUFFISANTES")
    rows[-1]["uncertainty"] = "1"
    result = calibration_audit(rows, repetitions=20)
    assert result["raw_test"]["error_rate"] == 0.25
    assert result["test_outside_dev_range"] == 1
    assert calibration_audit(rows, repetitions=20) == result


def test_single_test_article_does_not_produce_a_misleading_degenerate_interval():
    rows = calibration_rows()
    for row in rows:
        if row["split"] == "test":
            row["article_id"] = "only-test-article"
    result = calibration_audit(rows, repetitions=20)
    assert result["n_test_articles"] == 1
    assert all(v["ci95"] is None for v in result["difference_calibrated_minus_raw"].values())


def study_fixture():
    schedule = make_schedule(["p1", "p2", "p3", "p4"], ["c1", "c2", "c3", "c4"])
    observations = [
        {**row, "seconds": "100" if row["condition"] == "manual" else "50", "prediction": "VRAI"}
        for row in schedule
    ]
    references = [{"case_id": f"c{i}", "reference": "VRAI"} for i in range(1, 5)]
    return schedule, observations, references


def test_schedule_is_deterministic_balanced_and_non_repeating():
    schedule, observations, references = study_fixture()
    assert schedule == make_schedule(["p1", "p2", "p3", "p4"], ["c1", "c2", "c3", "c4"])
    assert len({(r["participant_id"], r["case_id"]) for r in schedule}) == 16
    report = study_summary(schedule, observations, references, repetitions=20)
    delta = report["paired_participant_differences"]
    assert delta["seconds"]["mean"] == -50
    assert delta["relative_time_gain"]["mean"] == 0.5
    assert delta["error_rate"]["mean"] == 0
    assert report["bootstrap"]["unit"] == "participant"
    assert "p1" not in json.dumps(report)


@pytest.mark.parametrize(
    "defect", ["missing", "duplicate", "condition", "zero", "reference", "order"]
)
def test_study_rejects_silent_exclusions_and_protocol_deviations(defect):
    schedule, observations, references = study_fixture()
    if defect == "missing":
        observations.pop()
    elif defect == "duplicate":
        observations.append(copy.deepcopy(observations[0]))
    elif defect == "condition":
        observations[0]["condition"] = "other"
    elif defect == "zero":
        observations[0]["seconds"] = "0"
    elif defect == "reference":
        references.pop()
    else:
        schedule[0]["order"] = schedule[1]["order"]
    with pytest.raises(ValueError):
        study_summary(schedule, observations, references, repetitions=10)


def test_schedule_rejects_unbalanced_size_and_duplicate_ids():
    with pytest.raises(ValueError):
        make_schedule(["p1", "p2", "p3"], ["c1", "c2"])
    with pytest.raises(ValueError):
        make_schedule(["p1", "p1"], ["c1", "c2"])
