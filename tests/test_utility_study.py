"""Fiches aveugles et collecte : uniquement des exemples techniques fictifs."""

import csv
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from evaluation.platinum import study_summary
from evaluation.utility_study import FIELDS, merge_observations, prepare


def cases():
    return [
        {"case_id": f"fake{i}", "text": f"Cas fictif de test {i}", "lang": lang}
        for i, lang in enumerate(["fr", "ar", "tn", "fr"])
    ]


def test_preparation_contains_only_own_cases_and_never_references():
    schedule, payloads = prepare(cases(), ["p01", "p02"])
    assert len(schedule) == 8
    for person, payload in payloads.items():
        assert set(payload) == {"schema_version", "participant_id", "cases"}
        assert all(r["participant_id"] == person for r in payload["cases"])
        assert [r["order"] for r in payload["cases"]] == [1, 2, 3, 4]
        assert "reference" not in json.dumps(payload)


@pytest.mark.parametrize("bad", ["label", "duplicate_text", "path", "missing_text"])
def test_prepare_rejects_unblinded_or_invalid_data(bad):
    rows, people = cases(), ["p01", "p02"]
    if bad == "label":
        rows[0]["reference"] = "VRAI"
    elif bad == "duplicate_text":
        rows[0]["text"] = rows[1]["text"]
    elif bad == "path":
        people[0] = "../outside"
    else:
        rows[0].pop("text")
    with pytest.raises(ValueError):
        prepare(rows, people)


def test_merge_preserves_observations_and_rejects_duplicates(tmp_path):
    schedule, _ = prepare(cases(), ["p01", "p02"])
    rows = [
        {**r, "seconds": "60", "prediction": "VRAI", "status": "completed", "comment": ""}
        for r in schedule
    ]
    path = tmp_path / "observations.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    assert merge_observations([path]) == [{k: str(r[k]) for k in FIELDS} for r in rows]
    with pytest.raises(ValueError):
        merge_observations([path, path])


def test_not_completed_is_reported_as_task_failure_without_inventing_a_verdict():
    schedule, _ = prepare(cases(), ["p01", "p02"])
    observations = [
        {**r, "seconds": "240", "prediction": "VRAI", "status": "completed"} for r in schedule
    ]
    observations[0].update(prediction="", status="not_completed")
    refs = [{"case_id": r["case_id"], "reference": "VRAI"} for r in cases()]
    report = study_summary(schedule, observations, refs, repetitions=10)
    assert sum(v["n_not_completed"] for v in report["descriptive_conditions"].values()) == 1
    observations[0]["prediction"] = "PREUVES_INSUFFISANTES"
    with pytest.raises(ValueError):
        study_summary(schedule, observations, refs, repetitions=10)


def test_missing_order_is_a_clear_protocol_error():
    schedule, _ = prepare(cases(), ["p01", "p02"])
    refs = [{"case_id": r["case_id"], "reference": "VRAI"} for r in cases()]
    schedule[0].pop("order")
    with pytest.raises(ValueError, match="order"):
        study_summary(schedule, [], refs)


def test_javascript_collector_with_fake_dom_only():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node absent : contrôles JavaScript disponibles séparément")
    subprocess.run(
        [node, str(Path(__file__).with_name("test_study_ui.cjs"))], check=True, timeout=20
    )
