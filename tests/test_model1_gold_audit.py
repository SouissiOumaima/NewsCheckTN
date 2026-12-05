"""Audit Model 1 : données fictives, aucun modèle chargé ni corpus privé lu."""

import json

import pytest

from models.evaluation import audit_model1_gold as ga


def cases(n=30):
    return [
        {
            "id": f"F{i:03}",
            "text": "Contenu fictif interdit dans l'export",
            "label": ga.LABELS[i % 3],
            "modalite": "assertif",
            "lang": "fr" if i < n // 2 else "tn",
            "script": "latin" if i < n // 2 else "arabizi",
        }
        for i in range(n)
    ]


def test_f1_uses_three_fixed_classes():
    assert ga.f1(["AUTRE"], ["AUTRE"]) == pytest.approx(1 / 3)
    assert ga.f1(ga.LABELS, ga.LABELS) == 1


def test_audit_aligns_ids_not_file_order_and_does_not_export_text():
    rows = cases()
    pred = {seed: {r["id"]: r["label"] for r in reversed(rows)} for seed in ga.SEEDS}
    result = ga.audit(rows, [r["id"] for r in rows], pred, repetitions=20)
    assert result["averages"]["overall"] == {"n": 30, "mean": 1, "std": 0}
    assert result["averages"]["tn-arabizi"]["n"] == 15
    assert "Contenu fictif" not in json.dumps(result)


@pytest.mark.parametrize("bad", ["duplicate", "missing_id", "label", "seed"])
def test_rejects_unaligned_inputs(bad):
    rows = cases()
    ids = [r["id"] for r in rows]
    pred = {seed: {r["id"]: r["label"] for r in rows} for seed in ga.SEEDS}
    if bad == "duplicate":
        rows.append(dict(rows[0]))
    elif bad == "missing_id":
        pred[42].pop(ids[0])
    elif bad == "label":
        pred[42][ids[0]] = "INCONNU"
    else:
        del pred[2026]
    with pytest.raises(ValueError):
        ga.audit(rows, ids, pred)


def test_gap_reproducible_and_small_groups_do_not_get_interval():
    rows = cases()
    pred = {r["id"]: r["label"] if r["lang"] == "fr" else "AUTRE" for r in rows}
    a = ga.gap_interval(rows, pred, "fr", repetitions=20)
    assert a == ga.gap_interval(rows, pred, "fr", repetitions=20)
    assert a["difference_group_minus_rest"] > 0 and a["ci95"] is not None
    assert ga.gap_interval(rows[:20], pred, "tn")["ci95"] is None


def test_confidence_metrics_and_existing_filter_are_distinct():
    rows = cases(3)
    pred = {r["id"]: r["label"] for r in rows}
    probs = {r["id"]: {c: float(c == r["label"]) for c in ga.LABELS} for r in rows}
    result = ga.reliability(rows, pred, probs)
    assert result["ece_10"] == result["brier_multiclass_sum"] == 0
    assert result["auroc_correct_decision"] is None
    assert result["existing_filter"]["n_forwarded"] == 1
    assert result["existing_filter"]["recall"] == 1
    assert result["calibrated"] is False
    probs[rows[0]["id"]] = dict.fromkeys(ga.LABELS, 1)
    with pytest.raises(ValueError, match="Probabilités invalides"):
        ga.reliability(rows, pred, probs)


def test_error_categories_are_mechanical_and_ids_unique():
    rows = cases(36)
    pred = {
        seed: {r["id"]: ga.LABELS[(i + 1) % 3] for i, r in enumerate(rows)} for seed in ga.SEEDS
    }
    result = ga.audit(rows, [r["id"] for r in rows], pred, repetitions=20)
    assert len(result["error_sample"]) == 30
    assert len({e["id"] for e in result["error_sample"]}) == 30
    assert sum(result["error_categories"].values()) == 30
    assert "sans validation humaine" in result["error_annotation"]
