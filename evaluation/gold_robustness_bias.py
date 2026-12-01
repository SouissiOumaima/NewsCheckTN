"""Audit Gold — Robustesse aux paraphrases (INV), biais par sujet/source et calibration.

Évalue de manière reproductible, sans modèle externe obligatoire :
  1. Invariance aux paraphrases sémantiques (INV) sur le retrieval BM25 et le verdict ;
  2. Biais par sujet, type de source et langue (écarts d'exactitude, macro-F1 et abstention) ;
  3. Calibration (ECE, Brier), couverture, précision sélective et validité des citations.

Exécution depuis la racine du dépôt :
    python -X utf8 -m evaluation.gold_robustness_bias
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

from common.schemas import Claim, Evidence, Stance, StanceResult
from evaluation.metrics import (
    abstention_metrics,
    accuracy,
    brier_score,
    citation_validity_rate,
    expected_calibration_error,
    hit_at_k,
    macro_f1,
    mrr,
    paired_bootstrap_ci,
    recall_at_k,
    subgroup_bias_report,
)
from models.nli.bronze import predict as predict_bronze
from normalization.normalize import normalize
from rag_llm.retrieval.bm25 import BM25Index
from rag_llm.verdict import generate_verdict

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLAIMS = ROOT / "tests" / "fixtures" / "rag_llm" / "claims_dev.jsonl"
DEFAULT_EVIDENCE = ROOT / "tests" / "fixtures" / "rag_llm" / "evidence_dev.jsonl"
DEFAULT_PARAPHRASES = ROOT / "tests" / "fixtures" / "rag_llm" / "claims_dev_paraphrases.jsonl"
RESULTS_DIR = ROOT / "evaluation" / "results"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    union = sa | sb
    return len(sa & sb) / len(union) if union else 1.0


def _evaluate_claim_text(
    claim_id: str,
    text: str,
    index: BM25Index,
    k: int = 5,
) -> dict[str, Any]:
    doc = normalize(text)
    claim = Claim(text=doc.text, lang=doc.lang)
    evidences = index.search(doc.text, k=k)
    stances: list[StanceResult] = []
    for ev in evidences:
        stance_label, stance_conf = predict_bronze(claim.text, ev.text)
        stances.append(
            StanceResult(
                evidence=ev,
                stance=Stance(stance_label),
                confidence=stance_conf,
            )
        )
    verdict = generate_verdict(claim, stances)
    confidence = max(0.0, min(1.0, 1.0 - float(verdict.uncertainty)))
    return {
        "claim_id": claim_id,
        "retrieved_ids": [ev.doc_id for ev in evidences],
        "verdict": verdict.label.value,
        "confidence": confidence,
        "uncertainty": float(verdict.uncertainty),
        "cited_ids": list(verdict.citations),
    }


def run_gold_audit(
    claims_path: Path = DEFAULT_CLAIMS,
    evidence_path: Path = DEFAULT_EVIDENCE,
    paraphrases_path: Path = DEFAULT_PARAPHRASES,
    k: int = 5,
    n_boot: int = 1000,
    seed: int = 20261201,
    min_support: int = 3,
) -> dict[str, Any]:
    """Exécute l'audit complet INV + biais + calibration sur un jeu d'affirmations."""
    claim_rows = _load_jsonl(claims_path)
    ev_rows = _load_jsonl(evidence_path)
    para_rows = _load_jsonl(paraphrases_path)
    para_by_id = {row["claim_id"]: row for row in para_rows}

    corpus = [
        Evidence(
            doc_id=row["doc_id"],
            text=row["text"],
            source=row.get("source", ""),
            url=row.get("url"),
            date=row.get("date"),
        )
        for row in ev_rows
    ]
    index = BM25Index(corpus)

    gold_labels: list[str] = []
    gold_docs: list[set[str]] = []
    orig_preds: list[str] = []
    para_preds: list[str] = []
    orig_ret: list[list[str]] = []
    para_ret: list[list[str]] = []
    orig_confs: list[float] = []
    orig_cited: list[list[str]] = []
    orig_provided: list[set[str]] = []

    langs: list[str] = []
    scripts: list[str] = []
    topics: list[str] = []
    sources: list[str] = []

    jaccards: list[float] = []
    flips_by_lang: dict[str, list[int]] = {}

    for row in claim_rows:
        cid = row["claim_id"]
        if cid not in para_by_id:
            continue
        para_row = para_by_id[cid]
        res_orig = _evaluate_claim_text(cid, row["text"], index, k=k)
        res_para = _evaluate_claim_text(cid, para_row["paraphrase"], index, k=k)

        gold_labels.append(row["gold_label"])
        gold_docs.append(set(row.get("gold_doc_ids", [])))
        orig_preds.append(res_orig["verdict"])
        para_preds.append(res_para["verdict"])
        orig_ret.append(res_orig["retrieved_ids"])
        para_ret.append(res_para["retrieved_ids"])
        orig_confs.append(res_orig["confidence"])
        orig_cited.append(res_orig["cited_ids"])
        orig_provided.append(set(res_orig["retrieved_ids"]))

        lang = row.get("lang", para_row.get("lang", "unk"))
        langs.append(lang)
        scripts.append(row.get("script", para_row.get("script", "unk")))
        topics.append(para_row.get("topic", row.get("topic", "inconnu")))
        sources.append(para_row.get("source_type", row.get("source_type", "inconnue")))

        jaccards.append(_jaccard(res_orig["retrieved_ids"], res_para["retrieved_ids"]))
        flipped = int(res_orig["verdict"] != res_para["verdict"])
        flips_by_lang.setdefault(lang, []).append(flipped)

    n = len(gold_labels)
    verdict_flips = sum(a != b for a, b in zip(orig_preds, para_preds, strict=True))
    flip_rate = verdict_flips / n if n else 0.0

    # Bootstrap apparié paraphrase - original (exactitude et macro-F1)
    boot_acc = paired_bootstrap_ci(
        gold_labels, para_preds, orig_preds, metric_fn=accuracy, n_boot=n_boot, seed=seed
    )
    boot_f1 = paired_bootstrap_ci(
        gold_labels, para_preds, orig_preds, metric_fn=macro_f1, n_boot=n_boot, seed=seed
    )

    y_correct = [int(t == p) for t, p in zip(gold_labels, orig_preds, strict=True)]
    abst_orig = abstention_metrics(gold_labels, orig_preds)
    abst_para = abstention_metrics(gold_labels, para_preds)

    by_lang_metrics: dict[str, dict[str, float | int]] = {}
    for lang in sorted(set(langs)):
        idxs = [i for i, lg in enumerate(langs) if lg == lang]
        yt = [gold_labels[i] for i in idxs]
        po = [orig_preds[i] for i in idxs]
        pp = [para_preds[i] for i in idxs]
        flips = flips_by_lang.get(lang, [])
        by_lang_metrics[lang] = {
            "n": len(idxs),
            "accuracy_orig": accuracy(yt, po),
            "accuracy_para": accuracy(yt, pp),
            "macro_f1": macro_f1(yt, po),
            "macro_f1_para": macro_f1(yt, pp),
            "verdict_flip_rate": sum(flips) / len(flips) if flips else 0.0,
        }

    return {
        "exp_id": "EXP-E-002",
        "lot": "E",
        "task": "gold_robustness_bias",
        "model": "bm25+nli_bronze+gabarit",
        "split": claims_path.stem,
        "date": str(date.today()),
        "n_claims": n,
        "sha256": {
            "claims": _sha256_file(claims_path),
            "evidence": _sha256_file(evidence_path),
            "paraphrases": _sha256_file(paraphrases_path),
        },
        "metrics": {
            "accuracy_orig": accuracy(gold_labels, orig_preds),
            "accuracy_para": accuracy(gold_labels, para_preds),
            "macro_f1_orig": macro_f1(gold_labels, orig_preds),
            "macro_f1_para": macro_f1(gold_labels, para_preds),
            "verdict_flip_rate": flip_rate,
            "verdict_flips": verdict_flips,
            "retrieval_recall_at_5_orig": recall_at_k(gold_docs, orig_ret, k=k),
            "retrieval_recall_at_5_para": recall_at_k(gold_docs, para_ret, k=k),
            "retrieval_hit_at_5_orig": hit_at_k(gold_docs, orig_ret, k=k),
            "retrieval_hit_at_5_para": hit_at_k(gold_docs, para_ret, k=k),
            "retrieval_mrr_orig": mrr(gold_docs, orig_ret, k=k),
            "retrieval_mrr_para": mrr(gold_docs, para_ret, k=k),
            "retrieval_jaccard_at_5": sum(jaccards) / len(jaccards) if jaccards else 0.0,
            "citation_validity_rate": citation_validity_rate(orig_cited, orig_provided),
            "ece": expected_calibration_error(y_correct, orig_confs),
            "brier": brier_score(y_correct, orig_confs),
            "abstention_orig": abst_orig,
            "abstention_para": abst_para,
            "bootstrap_para_minus_orig_accuracy": boot_acc,
            "bootstrap_para_minus_orig_macro_f1": boot_f1,
            "by_lang": by_lang_metrics,
        },
        "bias": {
            "by_topic": subgroup_bias_report(
                gold_labels, orig_preds, topics, min_support=min_support
            ),
            "by_source_type": subgroup_bias_report(
                gold_labels, orig_preds, sources, min_support=min_support
            ),
            "by_script": subgroup_bias_report(
                gold_labels, orig_preds, scripts, min_support=min_support
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Gold : INV paraphrases, biais et calibration."
    )
    parser.add_argument("--claims", type=Path, default=DEFAULT_CLAIMS)
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--paraphrases", type=Path, default=DEFAULT_PARAPHRASES)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--n-boot", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    report = run_gold_audit(
        claims_path=args.claims,
        evidence_path=args.evidence,
        paraphrases_path=args.paraphrases,
        k=args.k,
        n_boot=args.n_boot,
        seed=args.seed,
    )
    out_path = args.out or (
        RESULTS_DIR / f"e_gold_robustness_bias_{date.today().strftime('%Y%m%d')}.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    m = report["metrics"]
    print(f"Audit Gold terminé (n={report['n_claims']}) -> {out_path}")
    r5_orig = m["retrieval_recall_at_5_orig"]
    r5_para = m["retrieval_recall_at_5_para"]
    print(
        f"  Retrieval R@5 : {r5_orig:.3f} -> {r5_para:.3f} "
        f"| MRR : {m['retrieval_mrr_orig']:.3f} -> {m['retrieval_mrr_para']:.3f} "
        f"| Jaccard@5 : {m['retrieval_jaccard_at_5']:.3f}"
    )
    print(
        f"  Verdict acc   : {m['accuracy_orig']:.3f} -> {m['accuracy_para']:.3f} "
        f"| macro-F1 : {m['macro_f1_orig']:.3f} -> {m['macro_f1_para']:.3f} "
        f"| flip rate : {m['verdict_flip_rate']:.3f} ({m['verdict_flips']}/{report['n_claims']})"
    )
    print(
        f"  Calibration   : ECE={m['ece']:.3f} | Brier={m['brier']:.3f} "
        f"| citations valides={m['citation_validity_rate']:.3f}"
    )
    print(
        f"  Biais écart max macro-F1 : sujet={report['bias']['by_topic']['max_gap_macro_f1']:.3f} "
        f"| source={report['bias']['by_source_type']['max_gap_macro_f1']:.3f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
