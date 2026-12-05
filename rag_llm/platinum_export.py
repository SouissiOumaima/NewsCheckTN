"""Lot D — Platinum : exporter les verdicts figés et leur incertitude NLI pour la calibration.

Format attendu par l'outil du Lot E (`docs/lot-e_protocole_platinum.md`, section 1) :

    id,article_id,split,configuration,uncertainty,reference,prediction

Aucune nouvelle génération ni nouvelle mesure : les lignes viennent des résultats déjà
enregistrés d'EXP-D-021 (`evaluation/results/lot-d_incertitude_{dev,test}.json`).
Le test Tunifact v1 est déjà connu (Silver, Gold) : toute calibration mesurée dessus
reste descriptive et ne remplace pas un nouveau test gelé.

Le CSV et le manifeste contiennent des identifiants de phrases : ils restent privés
(`data/interim/platinum/`, ignoré par Git) et sont transmis au Lot E par canal privé.

Usage : `python -X utf8 -m rag_llm.platinum_export` (depuis la racine du dépôt).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
from datetime import date
from pathlib import Path

from rag_llm.evaluate_retrieval import RESULTS_DIR, ROOT

CONFIGURATION = (
    "falcon-h1-3b-q4-json_seed42_hybrid-bm25-e5_reranker-off"
    "_nli-finetuned-exp-c-011_u-nli-exp-d-021"
)
SOURCES = {
    "dev": "lot-d_incertitude_dev.json",
    "test": "lot-d_incertitude_test.json",
}
SOURCE_RUNS = {
    "dev": "EXP-D-018 (dev, graine 42) + EXP-D-021",
    "test": "EXP-D-015 (test Tunifact v1, graine 42) + EXP-D-021 — test déjà connu, descriptif",
}
LABELS = {"VRAI", "FAUX", "TROMPEUR", "PREUVES_INSUFFISANTES"}
HEADER = ["id", "article_id", "split", "configuration", "uncertainty", "reference", "prediction"]
OUT_DIR = ROOT / "data" / "interim" / "platinum"
_ARTICLE = re.compile(r"^(tunifact-\d+)")


def label(value: str) -> str:
    out = value.strip().upper().replace(" ", "_").replace("-", "_")
    if out not in LABELS:
        raise SystemExit(f"Étiquette inconnue : {value!r}")
    return out


def article_id(claim_id: str) -> str:
    """Article d'origine si l'identifiant le contient ; sinon la phrase est son propre groupe."""
    m = _ARTICLE.match(claim_id)
    return m.group(1) if m else claim_id


def rows_for(split: str, payload: dict) -> list[dict]:
    out = []
    for r in payload["per_claim"]:
        u = float(r["u"])
        if not 0.0 <= u <= 1.0:
            raise SystemExit(f"Incertitude hors [0,1] : {r['claim_id']} = {u}")
        out.append(
            {
                "id": r["claim_id"],
                "article_id": article_id(r["claim_id"]),
                "split": split,
                "configuration": CONFIGURATION,
                "uncertainty": f"{u:.6f}",
                "reference": label(r["gold"]),
                "prediction": label(r["pred"]),
            }
        )
    return out


def check(rows: list[dict]) -> None:
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("Identifiants en double entre dev et test.")
    dev = {r["article_id"] for r in rows if r["split"] == "dev"}
    test = {r["article_id"] for r in rows if r["split"] == "test"}
    if dev & test:
        raise SystemExit(f"Articles communs à dev et test : {sorted(dev & test)}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT
        ).stdout.strip()
    except OSError:
        return "inconnu"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--splits", nargs="+", default=["dev", "test"], choices=["dev", "test"])
    p.add_argument("--output", type=Path, default=OUT_DIR / "verdicts_figes_lot-d.csv")
    args = p.parse_args()

    rows, sources = [], {}
    for split in args.splits:
        path = RESULTS_DIR / SOURCES[split]
        if not path.exists():
            raise SystemExit(f"Résultat absent : {path} (lancer d'abord EXP-D-021, -Split {split})")
        payload = json.loads(path.read_text(encoding="utf-8"))
        split_rows = rows_for(split, payload)
        rows += split_rows
        sources[split] = {
            "fichier": path.name,
            "sha256": sha256(path),
            "runs": SOURCE_RUNS[split],
            "verdicts_falcon": payload.get("source_verdicts"),
            "n": len(split_rows),
            "erreurs": sum(r["reference"] != r["prediction"] for r in split_rows),
        }
    check(rows)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    manifest = {
        "date": date.today().isoformat(),
        "commit": commit(),
        "configuration": CONFIGURATION,
        "csv": args.output.name,
        "csv_sha256": sha256(args.output),
        "sources": sources,
        "population": (
            "verdicts Falcon enregistrés (graine 42) dont les passages cités sont retrouvés "
            "par la recherche recalculée (contrôle d'EXP-D-021)"
        ),
        "comptages_hors_population": {
            "rejets_model_1": "non applicable : les évaluations du Lot D partent des affirmations "
            "déjà extraites (Model 1 non appelé)",
            "replis_et_sorties_invalides": "non relus ici ; voir experiments.md, EXP-D-015 "
            "(test) et EXP-D-018 (dev), taux de sorties valides par graine",
        },
        "article_id": "préfixe tunifact-N si présent, sinon l'identifiant de la phrase",
        "limites": [
            "test Tunifact v1 déjà vu : calibration mesurée dessus = descriptive",
            "petits effectifs ; aucune garantie par langue",
            "aucune nouvelle génération ni nouveau réglage",
        ],
    }
    man = args.output.with_suffix(".manifest.json")
    man.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for split, s in sources.items():
        print(f"{split:<5} {s['n']:>3} verdicts, {s['erreurs']:>2} erreurs  ({s['fichier']})")
    print(f"CSV : {args.output.relative_to(ROOT)}\nManifeste : {man.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
