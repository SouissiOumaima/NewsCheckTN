"""Tests Lot E — métriques communes, tableau de bord, audit Gold et benchmark FEVER."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evaluation.dashboard.data import (
    compare_result_records,
    extract_language_scores,
    flatten_numeric_metrics,
    infer_palier,
    load_result_files,
    parse_experiments_table,
    summarize_by_lot,
)
from evaluation.fever_benchmark import (
    evaluate_fever_retrieval,
    parse_fever_record,
    stratified_sample,
)
from evaluation.gold_robustness_bias import run_gold_audit
from evaluation.metrics import (
    abstention_metrics,
    accuracy,
    brier_score,
    citation_validity_rate,
    cohen_kappa,
    expected_calibration_error,
    faithfulness_and_invention_rates,
    hit_at_k,
    macro_f1,
    mrr,
    paired_bootstrap_ci,
    precision_recall_f1,
    recall_at_k,
    subgroup_bias_report,
)


def test_perfect_prediction():
    y = ["vrai", "faux", "vrai"]
    assert precision_recall_f1(y, y, "vrai")["f1"] == 1.0
    assert macro_f1(y, y) == 1.0
    assert accuracy(y, y) == 1.0


def test_recall_hit_and_mrr():
    rel = [{"a", "b"}, {"x"}]
    ret = [["a", "c", "b"], ["y", "x", "z"]]
    assert recall_at_k(rel, ret, k=2) == pytest.approx(0.75)
    assert hit_at_k(rel, ret, k=1) == pytest.approx(0.5)
    assert mrr(rel, ret, k=3) == pytest.approx(0.75)


def test_abstention_and_citations():
    yt = ["vrai", "faux", "preuves_insuffisantes", "preuves_insuffisantes"]
    yp = ["vrai", "vrai", "preuves_insuffisantes", "faux"]
    res = abstention_metrics(yt, yp)
    assert res["coverage"] == pytest.approx(0.75)
    assert res["abstention_rate"] == pytest.approx(0.25)
    assert res["selective_accuracy"] == pytest.approx(1 / 3)
    assert res["justified_abstention_rate"] == pytest.approx(0.5)

    assert citation_validity_rate([["d1", "d2"], ["d9"]], [{"d1", "d2"}, {"d3"}]) == pytest.approx(
        2 / 3
    )


def test_faithfulness_calibration_kappa_bootstrap_bias():
    audit = [
        {"fidele": True, "invente": False, "citations_total": 2, "citations_pertinentes": 2},
        {"fidele": False, "invente": True, "citations_total": 2, "citations_pertinentes": 1},
    ]
    fres = faithfulness_and_invention_rates(audit)
    assert fres["faithfulness_rate"] == pytest.approx(0.5)
    assert fres["invented_evidence_rate"] == pytest.approx(0.5)
    assert fres["citation_precision"] == pytest.approx(0.75)

    assert expected_calibration_error([1, 0], [1.0, 0.0]) == pytest.approx(0.0)
    assert brier_score([1, 0], [1.0, 0.0]) == pytest.approx(0.0)
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == pytest.approx(1.0)

    yt = ["vrai", "faux", "vrai", "faux"]
    boot = paired_bootstrap_ci(yt, yt, ["faux", "faux", "faux", "faux"], n_boot=200, seed=42)
    assert boot["diff"] > 0.0
    assert boot["ci_low"] >= 0.0

    bias = subgroup_bias_report(yt, yt, ["g1", "g1", "g2", "g2"], min_support=2)
    assert bias["max_gap_macro_f1"] == pytest.approx(0.0)
    assert bias["groups"]["g1"]["interpretable"] is True


def test_dashboard_data_helpers(tmp_path: Path):
    assert infer_palier("Gold : robustesse INV") == "Gold"
    assert infer_palier("Silver : dense retrieval") == "Silver"
    assert infer_palier("Palier Bronze BM25") == "Bronze"

    res_a = {
        "exp_id": "EXP-D-001",
        "lot": "D",
        "task": "retrieval",
        "model": "bm25",
        "metrics": {"recall_at_5": 0.6, "by_lang": {"fr": {"macro_f1": 0.7}}},
    }
    res_b = {
        "exp_id": "EXP-D-008",
        "lot": "D",
        "task": "retrieval",
        "model": "hybrid",
        "metrics": {"recall_at_5": 0.8, "by_lang": {"fr": {"macro_f1": 0.85}}},
    }
    (tmp_path / "a.json").write_text(json.dumps(res_a), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(res_b), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{bad json", encoding="utf-8")

    loaded = load_result_files(tmp_path)
    assert len(loaded) == 2
    assert flatten_numeric_metrics(loaded[0]["metrics"])["recall_at_5"] == pytest.approx(0.6)
    lang_rows = extract_language_scores(loaded)
    assert len(lang_rows) == 2
    diffs = compare_result_records(loaded[0], loaded[1])
    by_name = {d["metric"]: d["delta"] for d in diffs}
    assert by_name["recall_at_5"] == pytest.approx(0.2)

    exp_md = tmp_path / "experiments.md"
    exp_md.write_text(
        "| ID | Date | Lot | Tâche | Configuration | Métrique principale | Résultat | Décision |\n"
        "|----|------|-----|-------|---------------|---------------------|----------|----------|\n"
        "| EXP-E-002 | 2026-12-01 | E | Gold : INV | cfg | flip | 0.1 | ok |\n",
        encoding="utf-8",
    )
    rows = parse_experiments_table(exp_md)
    assert len(rows) == 1
    assert rows[0]["palier"] == "Gold"
    assert summarize_by_lot(rows)["E"]["Gold"] == 1


def test_gold_robustness_bias_on_dev():
    report = run_gold_audit(n_boot=100, seed=42)
    assert report["n_claims"] == 20
    assert 0.0 <= report["metrics"]["verdict_flip_rate"] <= 1.0
    assert report["metrics"]["citation_validity_rate"] == pytest.approx(1.0)
    assert "by_topic" in report["bias"]
    assert "by_source_type" in report["bias"]


def test_fever_helpers_and_retrieval():
    raw_rows = [
        {
            "id": "1",
            "claim": "Paris is the capital of France.",
            "label": "SUPPORTS",
            "evidence": [["Paris", "0", "Paris is the capital and most populous city of France."]],
        },
        {
            "id": "2",
            "claim": "Berlin is the capital of Spain.",
            "label": "REFUTES",
            "evidence": [["Berlin", "0", "Berlin is the capital and largest city of Germany."]],
        },
        {
            "id": "3",
            "claim": "Tunis hosted the 2099 Olympics.",
            "label": "NOT ENOUGH INFO",
            "evidence": [["Tunis", "0", "Tunis is the capital of Tunisia."]],
        },
    ]
    parsed = [parse_fever_record(r) for r in raw_rows]
    clean = [r for r in parsed if r is not None]
    assert len(clean) == 3
    sampled = stratified_sample(clean, per_class=1, seed=42)
    assert len(sampled) == 3
    ret = evaluate_fever_retrieval(sampled, k=2, seed=42, n_boot=50)
    assert ret["n_verifiable_queries"] == 2
    assert ret["bm25_recall_at_5"] == pytest.approx(1.0)
