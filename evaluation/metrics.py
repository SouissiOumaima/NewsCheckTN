"""Lot E — Métriques d'évaluation communes (Bronze, Silver et Gold)."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence


def precision_recall_f1(y_true: list[str], y_pred: list[str], positive: str) -> dict[str, float]:
    tp = sum(t == positive and p == positive for t, p in zip(y_true, y_pred, strict=True))
    fp = sum(t != positive and p == positive for t, p in zip(y_true, y_pred, strict=True))
    fn = sum(t == positive and p != positive for t, p in zip(y_true, y_pred, strict=True))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def accuracy(y_true: Sequence[str], y_pred: Sequence[str]) -> float:
    if not y_true:
        return 0.0
    correct = sum(t == p for t, p in zip(y_true, y_pred, strict=True))
    return correct / len(y_true)


def macro_f1(y_true: list[str], y_pred: list[str]) -> float:
    labels = sorted(set(y_true) | set(y_pred))
    if not labels:
        return 0.0
    return sum(precision_recall_f1(y_true, y_pred, lab)["f1"] for lab in labels) / len(labels)


def recall_at_k(relevant: list[set[str]], retrieved: list[list[str]], k: int) -> float:
    """Recall@k pour le retrieval (Lot D)."""
    if not relevant:
        return 0.0
    pairs = zip(relevant, retrieved, strict=True)
    hits = [len(rel & set(ret[:k])) / len(rel) for rel, ret in pairs if rel]
    return sum(hits) / len(hits) if hits else 0.0


def hit_at_k(relevant: list[set[str]], retrieved: list[list[str]], k: int) -> float:
    """Part des requêtes ayant au moins un passage pertinent dans le top-k."""
    if not relevant:
        return 0.0
    hits = [
        1.0 if (rel & set(ret[:k])) else 0.0
        for rel, ret in zip(relevant, retrieved, strict=True)
        if rel
    ]
    return sum(hits) / len(hits) if hits else 0.0


def mrr(relevant: list[set[str]], retrieved: list[list[str]], k: int | None = None) -> float:
    """Mean Reciprocal Rank sur les requêtes possédant au moins un passage pertinent."""
    if not relevant:
        return 0.0
    scores: list[float] = []
    for rel, ret in zip(relevant, retrieved, strict=True):
        if not rel:
            continue
        window = ret[:k] if k is not None else ret
        rr = 0.0
        for rank, doc_id in enumerate(window, start=1):
            if doc_id in rel:
                rr = 1.0 / rank
                break
        scores.append(rr)
    return sum(scores) / len(scores) if scores else 0.0


def abstention_metrics(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    abstain_label: str = "preuves_insuffisantes",
) -> dict[str, float]:
    """Mesure couverture, taux d'abstention, précision sélective et abstention justifiée."""
    if not y_true:
        return {
            "coverage": 0.0,
            "abstention_rate": 0.0,
            "selective_accuracy": 0.0,
            "justified_abstention_rate": 0.0,
        }
    pairs = list(zip(y_true, y_pred, strict=True))
    n = len(pairs)
    abstained = [p == abstain_label for _, p in pairs]
    decided = [(t, p) for t, p in pairs if p != abstain_label]
    gold_abstain = [(t, p) for t, p in pairs if t == abstain_label]

    coverage = len(decided) / n
    abstention_rate = sum(abstained) / n
    selective_accuracy = sum(t == p for t, p in decided) / len(decided) if decided else 0.0
    justified_abstention_rate = (
        sum(p == abstain_label for _, p in gold_abstain) / len(gold_abstain)
        if gold_abstain
        else 0.0
    )
    return {
        "coverage": coverage,
        "abstention_rate": abstention_rate,
        "selective_accuracy": selective_accuracy,
        "justified_abstention_rate": justified_abstention_rate,
    }


def citation_validity_rate(
    cited_ids_list: Sequence[Sequence[str]],
    provided_ids_list: Sequence[set[str]],
) -> float:
    """Part des identifiants cités effectivement présents dans les passages fournis."""
    total = 0
    valid = 0
    for cited, provided in zip(cited_ids_list, provided_ids_list, strict=True):
        for cid in cited:
            total += 1
            if cid in provided:
                valid += 1
    return valid / total if total else 1.0


def faithfulness_and_invention_rates(audit_rows: Sequence[dict[str, object]]) -> dict[str, float]:
    """Agrège une grille d'audit de fidélité (fidèle, fait inventé, citations pertinentes)."""
    if not audit_rows:
        return {
            "faithfulness_rate": 0.0,
            "invented_evidence_rate": 0.0,
            "citation_precision": 0.0,
        }
    n = len(audit_rows)
    faithful = sum(bool(r.get("fidele")) for r in audit_rows)
    invented = sum(bool(r.get("invente")) for r in audit_rows)
    cit_total = sum(int(r.get("citations_total", 0)) for r in audit_rows)
    cit_rel = sum(int(r.get("citations_pertinentes", 0)) for r in audit_rows)
    return {
        "faithfulness_rate": faithful / n,
        "invented_evidence_rate": invented / n,
        "citation_precision": cit_rel / cit_total if cit_total else 0.0,
    }


def expected_calibration_error(
    y_correct: Sequence[int | bool],
    confidences: Sequence[float],
    n_bins: int = 10,
) -> float:
    """Expected Calibration Error (ECE) par intervalles réguliers sur [0, 1]."""
    if not y_correct:
        return 0.0
    pairs = list(zip(y_correct, confidences, strict=True))
    n = len(pairs)
    ece = 0.0
    for idx in range(n_bins):
        low = idx / n_bins
        high = (idx + 1) / n_bins
        if idx == n_bins - 1:
            bucket = [(int(c), p) for c, p in pairs if low <= p <= high]
        else:
            bucket = [(int(c), p) for c, p in pairs if low <= p < high]
        if not bucket:
            continue
        acc = sum(c for c, _ in bucket) / len(bucket)
        conf = sum(p for _, p in bucket) / len(bucket)
        ece += (len(bucket) / n) * abs(acc - conf)
    return ece


def brier_score(y_correct: Sequence[int | bool], confidences: Sequence[float]) -> float:
    """Score de Brier moyen sur des décisions binaires (juste=1 / faux=0)."""
    if not y_correct:
        return 0.0
    pairs = list(zip(y_correct, confidences, strict=True))
    return sum((float(p) - float(int(c))) ** 2 for c, p in pairs) / len(pairs)


def cohen_kappa(ann_a: Sequence[str], ann_b: Sequence[str]) -> float:
    """Kappa de Cohen entre deux séries d'étiquettes alignées."""
    if not ann_a:
        return 0.0
    pairs = list(zip(ann_a, ann_b, strict=True))
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    labels = sorted(set(ann_a) | set(ann_b))
    pe = sum(
        (sum(a == lab for a in ann_a) / n) * (sum(b == lab for b in ann_b) / n) for lab in labels
    )
    if math.isclose(1.0 - pe, 0.0):
        return 0.0
    return (po - pe) / (1.0 - pe)


def paired_bootstrap_ci(
    y_true: Sequence[str],
    pred_a: Sequence[str],
    pred_b: Sequence[str],
    metric_fn: Callable[[list[str], list[str]], float] = macro_f1,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """Bootstrap apparié pour l'écart metric(A) - metric(B), IC 95 % et p-valeur unilatérale."""
    n = len(y_true)
    if n == 0:
        return {"diff": 0.0, "ci_low": 0.0, "ci_high": 0.0, "p_value": 1.0}
    yt = list(y_true)
    pa = list(pred_a)
    pb = list(pred_b)
    observed = metric_fn(yt, pa) - metric_fn(yt, pb)
    rng = random.Random(seed)
    diffs: list[float] = []
    for _ in range(n_boot):
        idxs = [rng.randrange(n) for _ in range(n)]
        st = [yt[i] for i in idxs]
        sa = [pa[i] for i in idxs]
        sb = [pb[i] for i in idxs]
        diffs.append(metric_fn(st, sa) - metric_fn(st, sb))
    diffs.sort()
    ci_low = diffs[int(0.025 * (n_boot - 1))]
    ci_high = diffs[int(0.975 * (n_boot - 1))]
    p_value = sum(d <= 0.0 for d in diffs) / n_boot
    return {
        "diff": observed,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "p_value": p_value,
    }


def subgroup_bias_report(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    groups: Sequence[str],
    min_support: int = 5,
) -> dict[str, object]:
    """Calcule exactitude et macro-F1 par groupe (sujet, source ou langue) et écarts max."""
    by_group: dict[str, dict[str, float | int | bool]] = {}
    unique_groups = sorted(set(groups))
    for grp in unique_groups:
        yt = [t for t, g in zip(y_true, groups, strict=True) if g == grp]
        yp = [p for p, g in zip(y_pred, groups, strict=True) if g == grp]
        by_group[grp] = {
            "n": len(yt),
            "interpretable": len(yt) >= min_support,
            "accuracy": accuracy(yt, yp),
            "macro_f1": macro_f1(yt, yp),
        }
    eligible = [v for v in by_group.values() if v["interpretable"]]
    max_gap_f1 = (
        max(float(v["macro_f1"]) for v in eligible) - min(float(v["macro_f1"]) for v in eligible)
        if len(eligible) >= 2
        else 0.0
    )
    max_gap_acc = (
        max(float(v["accuracy"]) for v in eligible) - min(float(v["accuracy"]) for v in eligible)
        if len(eligible) >= 2
        else 0.0
    )
    return {
        "min_support": min_support,
        "groups": by_group,
        "max_gap_macro_f1": max_gap_f1,
        "max_gap_accuracy": max_gap_acc,
    }
