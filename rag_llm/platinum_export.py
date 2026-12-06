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

from rag_llm.evaluate_retrieval import FIXTURES, RESULTS_DIR, ROOT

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
VERSION = 2
CLAIMS = {
    "dev": FIXTURES / "claims_dev.jsonl",
    "test": FIXTURES / "claims_tunifact_v1.jsonl",
}
_ARTICLE = re.compile(r"^(tunifact-\d+)")


def label(value: str) -> str:
    out = value.strip().upper().replace(" ", "_").replace("-", "_")
    if out not in LABELS:
        raise SystemExit(f"Étiquette inconnue : {value!r}")
    return out


def source_key(doc_id: str) -> str:
    """Article réel pour un passage TuniFact (`tunifact-N-...`), sinon le passage lui-même."""
    m = _ARTICLE.match(doc_id)
    return m.group(1) if m else doc_id


def article_groups(claims: list[dict]) -> dict[str, str]:
    """claim_id → groupe : affirmations reliées par un article (ou passage) de preuve commun.

    Les phrases sans preuve (inventées, hors sujet) forment chacune leur propre groupe.
    """
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    keys = {
        c["claim_id"]: sorted({source_key(d) for d in c.get("gold_doc_ids", [])}) for c in claims
    }
    for cid, ks in keys.items():
        for k in ks:
            parent[find("doc:" + k)] = find("claim:" + cid)
    members: dict[str, set[str]] = {}
    for cid, ks in keys.items():
        members.setdefault(find("claim:" + cid), set()).update(ks)
    out = {}
    for cid in keys:
        group = sorted(members[find("claim:" + cid)])
        out[cid] = "+".join(group) if group else f"sans-preuve:{cid}"
    return out


def article_id(claim_id: str, groups: dict[str, str]) -> str:
    if claim_id in groups:
        return groups[claim_id]
    if claim_id.startswith("dev-hs"):
        return f"hors-sujet:{claim_id}"
    raise SystemExit(f"Affirmation sans origine connue : {claim_id}")


def load_groups(split: str) -> dict[str, str]:
    with CLAIMS[split].open(encoding="utf-8") as f:
        return article_groups([json.loads(line) for line in f if line.strip()])


def rows_for(split: str, payload: dict, groups: dict[str, str]) -> list[dict]:
    out = []
    for r in payload["per_claim"]:
        u = float(r["u"])
        if not 0.0 <= u <= 1.0:
            raise SystemExit(f"Incertitude hors [0,1] : {r['claim_id']} = {u}")
        out.append(
            {
                "id": r["claim_id"],
                "article_id": article_id(r["claim_id"], groups),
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
    dev = set().union(*(sources_of(r["article_id"]) for r in rows if r["split"] == "dev"))
    test = set().union(*(sources_of(r["article_id"]) for r in rows if r["split"] == "test"))
    if dev & test:
        raise SystemExit(f"Sources communes à dev et test : {sorted(dev & test)}")


def sources_of(group: str) -> set[str]:
    """Sources atomiques d'un groupe composite (« tunifact-1+tunifact-2 »)."""
    return set(group.split("+"))


def write_exports(rows: list[dict], manifest: dict, csv_path: Path) -> Path:
    """Écrit le CSV puis son manifeste sans jamais écraser un export figé existant."""
    man = csv_path.with_suffix(".manifest.json")
    existing = [p for p in (csv_path, man) if p.exists()]
    if existing:
        raise SystemExit(
            f"Export déjà présent, non écrasé : {[str(p) for p in existing]} "
            "(choisir une nouvelle version ou un autre --output)"
        )
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    manifest = {**manifest, "csv": csv_path.name, "csv_sha256": sha256(csv_path)}
    with man.open("x", encoding="utf-8") as f:
        f.write(json.dumps(manifest, ensure_ascii=False, indent=2))
    return man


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
    p.add_argument("--output", type=Path, default=OUT_DIR / f"verdicts_figes_lot-d_v{VERSION}.csv")
    args = p.parse_args()

    rows, sources = [], {}
    for split in args.splits:
        path = RESULTS_DIR / SOURCES[split]
        if not path.exists():
            raise SystemExit(f"Résultat absent : {path} (lancer d'abord EXP-D-021, -Split {split})")
        payload = json.loads(path.read_text(encoding="utf-8"))
        split_rows = rows_for(split, payload, load_groups(split))
        rows += split_rows
        sources[split] = {
            "fichier": path.name,
            "sha256": sha256(path),
            "runs": SOURCE_RUNS[split],
            "verdicts_falcon": payload.get("source_verdicts"),
            "n": len(split_rows),
            "groupes": len({r["article_id"] for r in split_rows}),
            "erreurs": sum(r["reference"] != r["prediction"] for r in split_rows),
        }
    check(rows)

    manifest = {
        "date": date.today().isoformat(),
        "commit": commit(),
        "configuration": CONFIGURATION,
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
        "version": VERSION,
        "remplace": "v1 (article_id = identifiant de la phrase), conservée sans modification",
        "article_id": {
            "test": "article TuniFact réel (tunifact-N) tiré des passages de preuve ; les "
            "traductions et reformulations d'un même article sont regroupées ; les 3 "
            "affirmations inventées (sans article) forment chacune un groupe sans-preuve:ID",
            "dev": "dev fictif (corpus de passages rédigés, tests/fixtures/rag_llm) : groupes "
            "d'affirmations partageant les mêmes passages ; sans passage : sans-preuve:ID ; "
            "10 phrases hors sujet (8 X-FACT, 2 rédigées) : hors-sujet:ID",
        },
        "limites": [
            "test Tunifact v1 déjà vu : calibration mesurée dessus = descriptive",
            "petits effectifs ; aucune garantie par langue",
            "aucune nouvelle génération ni nouveau réglage",
        ],
    }
    man = write_exports(rows, manifest, args.output)
    for split, s in sources.items():
        print(
            f"{split:<5} {s['n']:>3} verdicts, {s['erreurs']:>2} erreurs, "
            f"{s['groupes']:>2} groupes  ({s['fichier']})"
        )
    print(f"CSV : {args.output.relative_to(ROOT)}\nManifeste : {man.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
