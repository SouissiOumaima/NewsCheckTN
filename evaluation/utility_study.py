"""Préparer des fiches aveugles et fusionner des observations humaines locales."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

from evaluation.platinum import make_schedule, read_csv

ROOT = Path(__file__).resolve().parents[1]
FIELDS = [
    "participant_id",
    "case_id",
    "order",
    "condition",
    "seconds",
    "prediction",
    "status",
    "comment",
]


def prepare(cases, participants):
    allowed = {"case_id", "text", "lang", "topic"}
    if any(set(row) - allowed for row in cases):
        raise ValueError("Fiches aveugles : colonnes autorisées case_id,text,lang,topic seulement")
    if any(
        not isinstance(row.get(k), str) or not row[k].strip()
        for row in cases
        for k in ("case_id", "text", "lang")
    ):
        raise ValueError("Cas incomplet : case_id, text et lang requis")
    if any(row["lang"] not in {"fr", "ar", "tn"} for row in cases):
        raise ValueError("Langue autorisée : fr, ar ou tn")
    if any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", p) for p in participants):
        raise ValueError("Pseudonymes courts requis, sans espaces ni chemins")
    case_ids = [r["case_id"] for r in cases]
    if len({r["text"].strip() for r in cases}) != len(cases):
        raise ValueError("Textes exactement dupliqués dans le jeu d'étude")
    schedule = make_schedule(participants, case_ids)
    by_id = {r["case_id"]: r for r in cases}
    payloads = {
        person: {
            "schema_version": 1,
            "participant_id": person,
            "cases": [
                {**row, "text": by_id[row["case_id"]]["text"]}
                for row in schedule
                if row["participant_id"] == person
            ],
        }
        for person in participants
    }
    return schedule, payloads


def merge_observations(paths):
    rows, seen = [], set()
    for path in paths:
        incoming = read_csv(path)
        if not incoming or any(not set(FIELDS) <= set(r) for r in incoming):
            raise ValueError("Export vide ou colonnes manquantes")
        for row in incoming:
            key = (row["participant_id"], row["case_id"])
            if key in seen:
                raise ValueError(
                    "Observations dupliquées ; ne pas charger deux versions d'un export"
                )
            seen.add(key)
            rows.append({k: row[k] for k in FIELDS})
    return rows


def write_csv(path, rows, fields):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    prep = subs.add_parser("prepare")
    prep.add_argument("--cases", type=Path, required=True)
    prep.add_argument("--participants", nargs="+", required=True)
    prep.add_argument("--output", type=Path, required=True)
    merge = subs.add_parser("merge")
    merge.add_argument("--input", type=Path, nargs="+", required=True)
    merge.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Sortie existante : refus d'écraser")
    if args.command == "merge":
        rows = merge_observations(args.input)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_csv(args.output, rows, FIELDS)
        print(json.dumps({"n_observations": len(rows)}))
        return
    cases = [
        json.loads(s) for s in args.cases.read_text(encoding="utf-8-sig").splitlines() if s.strip()
    ]
    schedule, payloads = prepare(cases, args.participants)
    args.output.mkdir(parents=True)
    coordinator = args.output / "coordinateur"
    coordinator.mkdir()
    public = args.output / "participants"
    public.mkdir()
    write_csv(
        coordinator / "planning.csv", schedule, ["participant_id", "case_id", "order", "condition"]
    )
    hashes = {}
    for person, payload in payloads.items():
        path = public / f"{person}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        hashes[person] = hashlib.sha256(path.read_bytes()).hexdigest()
    shutil.copyfile(ROOT / "evaluation/study_ui/index.html", public / "outil_etude.html")
    shutil.copyfile(ROOT / "evaluation/study_ui/app.js", public / "app.js")
    (coordinator / "manifest.json").write_text(
        json.dumps(
            {
                "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
                "planning_sha256": hashlib.sha256(
                    (coordinator / "planning.csv").read_bytes()
                ).hexdigest(),
                "payload_sha256": hashes,
                "n_participants": len(payloads),
                "n_cases": len(cases),
                "references_included": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {"n_participants": len(payloads), "n_cases": len(cases), "references_included": False}
        )
    )


if __name__ == "__main__":
    main()
