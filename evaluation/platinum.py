"""Outils hors ligne Platinum ; aucune mesure humaine ni donnée réelle fournie."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from pathlib import Path

VERDICTS = {"VRAI", "FAUX", "TROMPEUR", "PREUVES_INSUFFISANTES"}
SEED = 20261205


def nonempty(row, field):
    value = row[field].strip()
    if not value:
        raise ValueError(f"Champ vide : {field}")
    return value


def verdict(value):
    value = value.strip().upper()
    if value not in VERDICTS:
        raise ValueError("Verdict hors nomenclature")
    return value


def number(value, low, high=math.inf):
    result = float(value)
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError("Nombre non fini ou hors domaine")
    return result


def interval(values):
    values = sorted(values)
    return [
        values[int(0.025 * len(values))],
        values[min(int(0.975 * len(values)), len(values) - 1)],
    ]


def study_order(row):
    try:
        order = int(row["order"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Colonne order absente ou invalide") from exc
    if order < 1:
        raise ValueError("Ordre strictement positif requis")
    return order


def binary_metrics(errors, uncertainty):
    from sklearn.metrics import roc_auc_score

    n = len(errors)
    if not n or len(uncertainty) != n:
        raise ValueError("Mesure vide ou désalignée")
    bins = []
    for i in range(10):
        ix = [j for j, u in enumerate(uncertainty) if min(int(u * 10), 9) == i]
        if ix:
            bins.append(
                {
                    "bin": i,
                    "n": len(ix),
                    "mean_uncertainty": statistics.mean(uncertainty[j] for j in ix),
                    "error_rate": statistics.mean(errors[j] for j in ix),
                }
            )
    return {
        "n": n,
        "error_rate": statistics.mean(errors),
        "brier": statistics.mean((u - e) ** 2 for u, e in zip(uncertainty, errors, strict=True)),
        "ece10": sum(b["n"] / n * abs(b["mean_uncertainty"] - b["error_rate"]) for b in bins),
        "auroc_error": float(roc_auc_score(errors, uncertainty)) if len(set(errors)) == 2 else None,
        "bins": bins,
    }


def calibration_audit(rows, repetitions=1000):
    from sklearn.isotonic import IsotonicRegression

    if repetitions < 2:
        raise ValueError("Au moins deux tirages requis")
    splits = {"dev": [], "test": []}
    seen, configs = set(), set()
    for row in rows:
        item_id = nonempty(row, "id")
        if item_id in seen or row["split"] not in splits:
            raise ValueError("ID dupliqué ou split invalide")
        seen.add(item_id)
        configs.add(nonempty(row, "configuration"))
        splits[row["split"]].append(
            {
                "article": nonempty(row, "article_id"),
                "u": number(row["uncertainty"], 0, 1),
                "error": int(verdict(row["reference"]) != verdict(row["prediction"])),
            }
        )
    dev, test = splits["dev"], splits["test"]
    if not dev or not test or len(configs) != 1:
        raise ValueError("Dev/test non vides et configuration unique requis")
    if {r["article"] for r in dev} & {r["article"] for r in test}:
        raise ValueError("Articles communs entre dev et test")
    if len({r["error"] for r in dev}) != 2 or len({r["u"] for r in dev}) < 2:
        raise ValueError("Dev insuffisant : succès, erreur et deux incertitudes requis")
    model = IsotonicRegression(increasing=True, out_of_bounds="clip").fit(
        [r["u"] for r in dev], [r["error"] for r in dev]
    )
    raw = [r["u"] for r in test]
    calibrated = model.predict(raw).tolist()
    errors = [r["error"] for r in test]
    before, after = binary_metrics(errors, raw), binary_metrics(errors, calibrated)
    rng = random.Random(SEED)
    differences = {"brier": [], "ece10": []}
    clusters = {}
    for index, row in enumerate(test):
        clusters.setdefault(row["article"], []).append(index)
    article_ids = sorted(clusters)
    for _ in range(repetitions if len(article_ids) >= 2 else 0):
        sampled_articles = rng.choices(article_ids, k=len(article_ids))
        indices = [i for article in sampled_articles for i in clusters[article]]
        e = [errors[i] for i in indices]
        a = binary_metrics(e, [raw[i] for i in indices])
        b = binary_metrics(e, [calibrated[i] for i in indices])
        for metric in differences:
            differences[metric].append(b[metric] - a[metric])
    return {
        "status": "mesure hors ligne ; adoption et intégration non automatiques",
        "target": "P(verdict incorrect), pas fidélité ni vérité",
        "method": "isotonic_increasing_dev_only_clip",
        "n_dev": len(dev),
        "n_test": len(test),
        "n_test_articles": len(article_ids),
        "test_outside_dev_range": sum(
            u < min(r["u"] for r in dev) or u > max(r["u"] for r in dev) for u in raw
        ),
        "fit": {"x": model.X_thresholds_.tolist(), "y": model.y_thresholds_.tolist()},
        "raw_test": before,
        "calibrated_test": after,
        "difference_calibrated_minus_raw": {
            key: {"value": after[key] - before[key], "ci95": interval(vals) if vals else None}
            for key, vals in differences.items()
        },
        "bootstrap": {"repetitions": repetitions, "seed": SEED, "unit": "article"},
        "limitations": [
            "petit test : IC fragiles",
            "IC non estimables avec un seul article test",
            "audit de doublons sémantiques séparé requis",
        ],
    }


def make_schedule(participants, cases):
    if (
        len(participants) < 2
        or len(cases) < 2
        or len(participants) % 2
        or len(cases) % 2
        or len(set(participants)) != len(participants)
        or len(set(cases)) != len(cases)
        or any(not value.strip() for value in [*participants, *cases])
    ):
        raise ValueError("Listes uniques, non vides, de tailles paires >= 2 requises")
    rng = random.Random(SEED)
    participants, cases = list(participants), list(cases)
    rng.shuffle(participants)
    rng.shuffle(cases)
    result = []
    for p_index, participant in enumerate(participants):
        assigned = [
            {
                "participant_id": participant,
                "case_id": case,
                "condition": "manual" if (p_index + c_index) % 2 == 0 else "assisted",
            }
            for c_index, case in enumerate(cases)
        ]
        rng.shuffle(assigned)
        result.extend({**row, "order": i + 1} for i, row in enumerate(assigned))
    return result


def study_summary(schedule, observations, references, repetitions=1000):
    if repetitions < 2:
        raise ValueError("Au moins deux tirages requis")
    expected = {}
    for row in schedule:
        key = (nonempty(row, "participant_id"), nonempty(row, "case_id"))
        order = study_order(row)
        if key in expected or row["condition"] not in {"manual", "assisted"} or order < 1:
            raise ValueError("Planning invalide")
        expected[key] = (order, row["condition"])
    participants = sorted({p for p, _ in expected})
    if len(participants) < 2:
        raise ValueError("Au moins deux participants requis")
    case_set = {c for _, c in expected}
    ref = {nonempty(r, "case_id"): verdict(r["reference"]) for r in references}
    if len(ref) != len(references) or set(ref) != case_set:
        raise ValueError("Références dupliquées ou différentes du planning")
    for participant in participants:
        assigned = [v for (p, _), v in expected.items() if p == participant]
        if sorted(o for o, _ in assigned) != list(range(1, len(assigned) + 1)):
            raise ValueError("Ordre incomplet ou répété")
        counts = [sum(c == condition for _, c in assigned) for condition in ("manual", "assisted")]
        if not counts[0] or counts[0] != counts[1]:
            raise ValueError("Conditions non équilibrées par participant")
        if {c for p, c in expected if p == participant} != case_set:
            raise ValueError("Cas différents entre participants")
    for case in case_set:
        conditions = [c for (p, item), (_, c) in expected.items() if item == case]
        if conditions.count("manual") != conditions.count("assisted"):
            raise ValueError("Conditions non équilibrées par cas")
    seen, cells = set(), {}
    for row in observations:
        key = (nonempty(row, "participant_id"), nonempty(row, "case_id"))
        if (
            key in seen
            or key not in expected
            or expected[key] != (study_order(row), row["condition"])
        ):
            raise ValueError("Observation dupliquée ou hors planning")
        seen.add(key)
        seconds = number(row["seconds"], 0)
        if seconds == 0:
            raise ValueError("Durée positive requise")
        cell = cells.setdefault((key[0], row["condition"]), [])
        status = row.get("status", "completed")
        if status == "not_completed":
            if row.get("prediction", "").strip():
                raise ValueError("Cas non terminé avec un verdict : incohérence")
            error = 1
        elif status == "completed":
            error = int(verdict(row["prediction"]) != ref[key[1]])
        else:
            raise ValueError("Statut d'observation invalide")
        cell.append((seconds, error, int(status == "not_completed")))
    if seen != set(expected):
        raise ValueError("Étude incomplète : ne pas ignorer les observations manquantes")
    differences, raw = [], {"manual": [], "assisted": []}
    for p in participants:
        values = {}
        for condition in raw:
            items = cells[p, condition]
            values[condition] = [statistics.mean(x[i] for x in items) for i in (0, 1)]
            raw[condition].extend(items)
        manual, assisted = values["manual"], values["assisted"]
        differences.append(
            {
                "seconds": assisted[0] - manual[0],
                "error_rate": assisted[1] - manual[1],
                "relative_time_gain": 1 - assisted[0] / manual[0],
            }
        )
    rng = random.Random(SEED)
    boot = {key: [] for key in differences[0]}
    for _ in range(repetitions):
        sample = rng.choices(differences, k=len(differences))
        for key in boot:
            boot[key].append(statistics.mean(r[key] for r in sample))
    return {
        "n_participants": len(participants),
        "n_cases": len(case_set),
        "n_observations": len(observations),
        "descriptive_conditions": {
            c: {
                "mean_seconds": statistics.mean(x[0] for x in items),
                "error_rate": statistics.mean(x[1] for x in items),
                "n_not_completed": sum(x[2] for x in items),
            }
            for c, items in raw.items()
        },
        "paired_participant_differences": {
            key: {"mean": statistics.mean(r[key] for r in differences), "ci95": interval(vals)}
            for key, vals in boot.items()
        },
        "bootstrap": {"repetitions": repetitions, "seed": SEED, "unit": "participant"},
        "limitations": [
            "pas de preuve de non-infériorité",
            "petit échantillon : pilote exploratoire",
            "bootstrap par participant : variance entre cas non rééchantillonnée",
            "cas non terminés comptés comme échecs de tâche, pas comme verdicts faux",
        ],
    }


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    calibration = sub.add_parser("calibration")
    calibration.add_argument("--input", type=Path, required=True)
    schedule = sub.add_parser("schedule")
    schedule.add_argument("--participants", nargs="+", required=True)
    schedule.add_argument("--cases", nargs="+", required=True)
    study = sub.add_parser("study")
    study.add_argument("--schedule", type=Path, required=True)
    study.add_argument("--observations", type=Path, required=True)
    study.add_argument("--references", type=Path, required=True)
    for command in (calibration, schedule, study):
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Sortie existante : refus d'écraser")
    if args.command == "schedule":
        rows = make_schedule(args.participants, args.cases)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=["participant_id", "case_id", "order", "condition"]
            )
            writer.writeheader()
            writer.writerows(rows)
        print(json.dumps({"n_assignments": len(rows), "seed": SEED}))
        return
    if args.command == "calibration":
        paths = [args.input]
        result = calibration_audit(read_csv(args.input))
    else:
        paths = [args.schedule, args.observations, args.references]
        result = study_summary(*(read_csv(p) for p in paths))
    result["input_sha256"] = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "terminé", "operation": args.command}))


if __name__ == "__main__":
    main()
