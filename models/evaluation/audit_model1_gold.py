"""Audit descriptif des prédictions figées Model 1 ; sorties sans texte du corpus."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from collections import Counter
from pathlib import Path

LABELS = ("AFFIRMATION", "OPINION", "AUTRE")
SEEDS = (42, 123, 2026)
GROUPS = {
    "fr": ("lang", "fr"),
    "ar": ("lang", "ar"),
    "tn": ("lang", "tn"),
    "tn-arabic": ("script", "arabic"),
    "tn-arabizi": ("script", "arabizi"),
    "tn-mixed": ("script", "mixed"),
}


def unique(rows, kind):
    result = {r["id"]: r for r in rows}
    if len(result) != len(rows):
        raise ValueError(f"IDs dupliqués : {kind}")
    return result


def f1(gold, pred):
    correct = Counter(g for g, p in zip(gold, pred, strict=True) if g == p)
    gc, pc = Counter(gold), Counter(pred)
    return sum(2 * correct[c] / (gc[c] + pc[c]) if gc[c] + pc[c] else 0.0 for c in LABELS) / len(
        LABELS
    )


def scores(gold, pred):
    if not gold:
        return {"n": 0, "macro_f1": None, "accuracy": None}
    return {
        "n": len(gold),
        "macro_f1": f1(gold, pred),
        "accuracy": sum(g == p for g, p in zip(gold, pred, strict=True)) / len(gold),
    }


def group_ids(rows, group):
    key, value = GROUPS[group]
    return [r["id"] for r in rows if r[key] == value and (key != "script" or r["lang"] == "tn")]


def gap_interval(rows, predictions, group, repetitions=1000):
    selected = set(group_ids(rows, group))
    a = [r for r in rows if r["id"] in selected]
    b = [r for r in rows if r["id"] not in selected]
    if not a or not b:
        return None

    def metric(items):
        return f1([r["label"] for r in items], [predictions[r["id"]] for r in items])

    result = {
        "difference_group_minus_rest": metric(a) - metric(b),
        "ci95": None,
        "n_group": len(a),
        "n_rest": len(b),
        "exploratory": True,
    }
    if min(len(a), len(b)) < 15:
        return result
    rng = random.Random(20261202)
    values = sorted(
        metric(rng.choices(a, k=len(a))) - metric(rng.choices(b, k=len(b)))
        for _ in range(repetitions)
    )
    result["ci95"] = [
        values[int(0.025 * repetitions)],
        values[min(int(0.975 * repetitions), repetitions - 1)],
    ]
    return result


def category(row, predicted):
    gold, mod = row["label"], row.get("modalite", "")
    if gold == "OPINION":
        return "opinion_vers_affirmation" if predicted == "AFFIRMATION" else "opinion_vers_autre"
    if gold == "AUTRE" and mod in {"hypothétique", "conditionnel", "souhait", "interrogatif"}:
        return "autre_" + mod
    if gold == "AFFIRMATION":
        return "affirmation_non_reconnue"
    return "autre_confusion"


def reliability(rows, predictions, probabilities):
    if set(probabilities) != {r["id"] for r in rows}:
        raise ValueError("IDs des probabilités différents du test")
    confidence, correct, briers = [], [], []
    forwarded, gold_aff, true_aff, argmax_aff, true_argmax_aff = 0, 0, 0, 0, 0
    for row in rows:
        values = [float(probabilities[row["id"]][c]) for c in LABELS]
        if (
            any(not math.isfinite(v) or not 0 <= v <= 1 for v in values)
            or abs(sum(values) - 1) > 1e-5
        ):
            raise ValueError("Probabilités invalides")
        predicted = LABELS[max(range(3), key=values.__getitem__)]
        if predicted != predictions[row["id"]]:
            raise ValueError("Argmax différent des prédictions archivées")
        confidence.append(max(values))
        correct.append(predicted == row["label"])
        briers.append(
            sum((p - int(c == row["label"])) ** 2 for c, p in zip(LABELS, values, strict=True))
        )
        kept = predicted == "AFFIRMATION" and values[0] >= 0.5
        argmax_aff += int(predicted == "AFFIRMATION")
        true_argmax_aff += int(predicted == "AFFIRMATION" and row["label"] == "AFFIRMATION")
        forwarded += int(kept)
        gold_aff += int(row["label"] == "AFFIRMATION")
        true_aff += int(kept and row["label"] == "AFFIRMATION")
    bins = []
    for i in range(10):
        ix = [j for j, c in enumerate(confidence) if min(int(c * 10), 9) == i]
        if ix:
            bins.append(
                {
                    "bin": i,
                    "n": len(ix),
                    "confidence": statistics.mean(confidence[j] for j in ix),
                    "accuracy": statistics.mean(correct[j] for j in ix),
                }
            )
    positive = [c for c, ok in zip(confidence, correct, strict=True) if ok]
    negative = [c for c, ok in zip(confidence, correct, strict=True) if not ok]
    auroc = (
        (
            sum((a > b) + 0.5 * (a == b) for a in positive for b in negative)
            / (len(positive) * len(negative))
        )
        if positive and negative
        else None
    )
    return {
        "n": len(rows),
        "seed": 42,
        "accuracy": statistics.mean(correct),
        "mean_confidence": statistics.mean(confidence),
        "ece_10": sum(b["n"] / len(rows) * abs(b["confidence"] - b["accuracy"]) for b in bins),
        "brier_multiclass_sum": statistics.mean(briers),
        "auroc_correct_decision": auroc,
        "bins": bins,
        "calibrated": False,
        "existing_filter": {
            "threshold": 0.5,
            "n_forwarded": forwarded,
            "n_argmax_affirmation": argmax_aff,
            "n_affirmations_rejected_by_threshold": argmax_aff - forwarded,
            "n_gold_affirmations_lost_by_threshold": true_argmax_aff - true_aff,
            "argmax_precision": true_argmax_aff / argmax_aff if argmax_aff else None,
            "argmax_recall": true_argmax_aff / gold_aff if gold_aff else None,
            "precision": true_aff / forwarded if forwarded else None,
            "recall": true_aff / gold_aff if gold_aff else None,
            "n_gold_affirmation": gold_aff,
        },
    }


def audit(dataset, test_ids, predictions, probabilities=None, repetitions=1000):
    by_id = unique(dataset, "corpus")
    if len(test_ids) != len(set(test_ids)) or not set(test_ids) <= set(by_id):
        raise ValueError("Split invalide")
    if set(predictions) != set(SEEDS):
        raise ValueError("Trois seeds attendus : 42, 123, 2026")
    for seed, pred in predictions.items():
        if set(pred) != set(test_ids) or any(p not in LABELS for p in pred.values()):
            raise ValueError(f"Prédictions invalides : seed {seed}")
    rows = [by_id[i] for i in test_ids]
    if not rows or any(r["label"] not in LABELS for r in rows):
        raise ValueError("Test vide ou labels invalides")
    per_seed = {}
    for seed, pred in predictions.items():
        groups = {}
        for group in GROUPS:
            ids = group_ids(rows, group)
            groups[group] = scores([by_id[i]["label"] for i in ids], [pred[i] for i in ids])
        per_seed[str(seed)] = {
            "overall": scores([r["label"] for r in rows], [pred[r["id"]] for r in rows]),
            "groups": groups,
        }
    averages = {}
    for name in ("overall", *GROUPS):
        blocks = [
            r["overall"] if name == "overall" else r["groups"][name] for r in per_seed.values()
        ]
        vals = [b["macro_f1"] for b in blocks if b["n"]]
        averages[name] = {
            "n": blocks[0]["n"],
            "mean": statistics.mean(vals) if vals else None,
            "std": statistics.stdev(vals) if len(vals) > 1 else None,
        }
    errors, seen = [], set()
    for seed in (42, 2026, 123):
        for row in sorted(rows, key=lambda r: r["id"]):
            predicted = predictions[seed][row["id"]]
            if predicted != row["label"] and row["id"] not in seen and len(errors) < 30:
                seen.add(row["id"])
                errors.append(
                    {
                        "id": row["id"],
                        "seed": seed,
                        "gold": row["label"],
                        "predicted": predicted,
                        "lang": row["lang"],
                        "script": row["script"],
                        "category": category(row, predicted),
                    }
                )
    gold = [r["label"] for r in rows]
    pred42 = [predictions[42][r["id"]] for r in rows]
    classes = {}
    for c in LABELS:
        tp = sum(g == p == c for g, p in zip(gold, pred42, strict=True))
        support, emitted = gold.count(c), pred42.count(c)
        classes[c] = {
            "support": support,
            "recall": tp / support if support else 0,
            "f1": 2 * tp / (support + emitted) if support + emitted else 0,
        }
    return {
        "operation": "audit descriptif de sorties figées, sans entraînement ni réglage",
        "n_test": len(rows),
        "per_seed": per_seed,
        "averages": averages,
        "gaps_seed42": {g: gap_interval(rows, predictions[42], g, repetitions) for g in GROUPS},
        "confusion_seed42": {
            c: {
                p: sum(g == c and q == p for g, q in zip(gold, pred42, strict=True)) for p in LABELS
            }
            for c in LABELS
        },
        "classes_seed42": classes,
        "error_sample": errors,
        "error_categories": dict(Counter(e["category"] for e in errors)),
        "error_annotation": (
            "catégories mécaniques proposées avec assistance IA, "
            "sans validation humaine indépendante"
        ),
        "reliability_seed42": reliability(rows, predictions[42], probabilities)
        if probabilities
        else None,
        "unmeasured": [
            "paraphrases humaines indépendantes",
            "biais par sujet ou source éditoriale",
            "calibration apprise ou choix d'un nouveau seuil",
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--split", type=Path, required=True)
    p.add_argument("--predictions", type=Path, nargs=3, required=True, help="ordre 42, 123, 2026")
    p.add_argument("--probabilities", type=Path)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        raise SystemExit("Sortie existante : refus d'écraser.")
    dataset = [
        json.loads(s)
        for s in args.dataset.read_text(encoding="utf-8-sig").splitlines()
        if s.strip()
    ]
    split = json.loads(args.split.read_text(encoding="utf-8-sig"))["test_ids"]

    def read_csv(path):
        with path.open(encoding="utf-8-sig", newline="") as f:
            return unique(list(csv.DictReader(f)), path.name)

    predictions = {
        seed: {i: r["label_predit"] for i, r in read_csv(path).items()}
        for seed, path in zip(SEEDS, args.predictions, strict=True)
    }
    result = audit(
        dataset, split, predictions, read_csv(args.probabilities) if args.probabilities else None
    )
    files = [args.dataset, args.split, *args.predictions]
    if args.probabilities:
        files.append(args.probabilities)
    result["input_sha256"] = {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in files}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "n_test": result["n_test"],
                "averages": result["averages"],
                "error_categories": result["error_categories"],
                "reliability_seed42": result["reliability_seed42"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
