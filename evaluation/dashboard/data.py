"""Couche de chargement et d'agrégation pour le tableau de bord d'évaluation (Lot E)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PALIER_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Gold",
        (
            "gold",
            "robustesse",
            "inv",
            "biais",
            "juge",
            "abstention",
            "calibration",
            "incertitude",
            "fuites",
            "polarité",
            "audit humain",
            "re-ranker",
        ),
    ),
    (
        "Silver",
        (
            "silver",
            "fever",
            "xlm-r",
            "mdeberta",
            "marbert",
            "aya",
            "falcon",
            "dense",
            "hybride",
            "3 graines",
            "ablation",
            "fine-tun",
        ),
    ),
    ("Bronze", ("bronze", "baseline", "bm25", "tf-idf", "règles", "gabarit", "eval_30")),
)


def infer_palier(task: str, config: str = "", decision: str = "") -> str:
    """Déduit le palier dominant (Bronze, Silver, Gold) à partir du libellé d'expérience."""
    blob = f"{task} {config} {decision}".lower()
    for palier, keywords in PALIER_KEYWORDS:
        if any(kw in blob for kw in keywords):
            return palier
    return "Autre"


def load_result_files(results_dir: Path) -> list[dict[str, Any]]:
    """Charge tous les fichiers JSON valides présents dans `evaluation/results/`."""
    if not results_dir.exists():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(results_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        entry = dict(payload)
        entry["_file"] = path.name
        records.append(entry)
    return records


def parse_experiments_table(experiments_path: Path) -> list[dict[str, str]]:
    """Extrait les lignes du tableau récapitulatif de `experiments.md`."""
    if not experiments_path.exists():
        return []
    lines = experiments_path.read_text(encoding="utf-8").splitlines()
    rows: list[dict[str, str]] = []
    in_table = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("| ID | Date | Lot |"):
            in_table = True
            continue
        if not in_table:
            continue
        if not stripped.startswith("|"):
            if rows:
                break
            continue
        if re.fullmatch(r"\|[\s\-|:]+\|", stripped):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 8:
            continue
        exp_id, date, lot, task, config, metric, result, decision = cells[:8]
        rows.append(
            {
                "id": exp_id,
                "date": date,
                "lot": lot,
                "task": task,
                "config": config,
                "metric": metric,
                "result": result,
                "decision": decision,
                "palier": infer_palier(task, config, decision),
            }
        )
    return rows


def flatten_numeric_metrics(metrics: dict[str, Any], prefix: str = "") -> dict[str, float]:
    """Aplatit récursivement les métriques numériques d'un résultat JSON."""
    flat: dict[str, float] = {}
    for key, value in metrics.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            flat[full_key] = float(value)
        elif isinstance(value, dict):
            flat.update(flatten_numeric_metrics(value, prefix=full_key))
    return flat


def extract_language_scores(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extrait les métriques par langue (fr / ar / tn) présentes dans les fichiers de résultats."""
    rows: list[dict[str, Any]] = []
    for rec in records:
        metrics = rec.get("metrics")
        if not isinstance(metrics, dict):
            continue
        by_lang = metrics.get("by_lang")
        if not isinstance(by_lang, dict):
            continue
        for lang, vals in sorted(by_lang.items()):
            if isinstance(vals, (int, float)) and not isinstance(vals, bool):
                rows.append(
                    {
                        "exp_id": rec.get("exp_id", rec.get("_file", "")),
                        "lot": rec.get("lot", "?"),
                        "task": rec.get("task", "?"),
                        "model": rec.get("model", "?"),
                        "lang": lang,
                        "score": float(vals),
                        "metric": "score",
                    }
                )
            elif isinstance(vals, dict):
                for metric_name in ("macro_f1", "f1", "accuracy", "recall_at_5", "mrr"):
                    val = vals.get(metric_name)
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        rows.append(
                            {
                                "exp_id": rec.get("exp_id", rec.get("_file", "")),
                                "lot": rec.get("lot", "?"),
                                "task": rec.get("task", "?"),
                                "model": rec.get("model", "?"),
                                "lang": lang,
                                "score": float(val),
                                "metric": metric_name,
                            }
                        )
                        break
    return rows


def compare_result_records(rec_a: dict[str, Any], rec_b: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare les métriques numériques communes de deux enregistrements (B - A)."""
    flat_a = flatten_numeric_metrics(
        rec_a.get("metrics", {}) if isinstance(rec_a.get("metrics"), dict) else {}
    )
    flat_b = flatten_numeric_metrics(
        rec_b.get("metrics", {}) if isinstance(rec_b.get("metrics"), dict) else {}
    )
    common = sorted(set(flat_a) & set(flat_b))
    return [
        {
            "metric": key,
            "val_a": flat_a[key],
            "val_b": flat_b[key],
            "delta": flat_b[key] - flat_a[key],
        }
        for key in common
    ]


def summarize_by_lot(exp_rows: list[dict[str, str]]) -> dict[str, dict[str, int]]:
    """Compte le nombre d'expériences par lot et par palier."""
    summary: dict[str, dict[str, int]] = {}
    for row in exp_rows:
        lot = row.get("lot", "?")
        palier = row.get("palier", "Autre")
        bucket = summary.setdefault(
            lot, {"total": 0, "Bronze": 0, "Silver": 0, "Gold": 0, "Autre": 0}
        )
        bucket["total"] += 1
        bucket[palier] = bucket.get(palier, 0) + 1
    return summary
