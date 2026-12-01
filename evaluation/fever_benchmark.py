"""Reproduction FEVER (Thorne et al., NAACL 2018) — Retrieval BM25 et NLI 3 classes.

Utilise les splits publics `copenlu/fever_gold_evidence` (`valid.jsonl` pour
l'apprentissage des baselines supervisées et `test.jsonl` pour l'évaluation gelée),
stockés hors dépôt dans `data/raw/fever/`.

Composants évalués :
  1. Retrieval : `rag_llm.retrieval.bm25.BM25Index` contre une baseline aléatoire
     (Recall@5, Hit@1, Hit@5, MRR, bootstrap apparié IC 95 %).
  2. NLI / Vérification 3 classes (`supports`, `refutes`, `neutral`) :
     - classe majoritaire ;
     - NLI Bronze lexical (`models.nli.bronze.predict_bronze`) ;
     - TF-IDF (claim + evidence) + régression logistique sur 3 graines (13, 42, 2026) ;
     - ablation `claim seul` (biais d'hypothèse FEVER, Schuster et al., 2019) ;
     - option `--with-encoder` : `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`
       (backbone NLI multilingue du Lot C, en inférence zero-shot).

Exécution depuis la racine du dépôt :
    python -X utf8 -m evaluation.fever_benchmark
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean, stdev
from typing import Any

from common.schemas import Evidence
from evaluation.metrics import (
    accuracy,
    brier_score,
    expected_calibration_error,
    hit_at_k,
    macro_f1,
    mrr,
    paired_bootstrap_ci,
    recall_at_k,
)
from models.nli.bronze import predict as predict_bronze
from rag_llm.retrieval.bm25 import BM25Index

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FEVER_DIR = ROOT / "data" / "raw" / "fever"
RESULTS_DIR = ROOT / "evaluation" / "results"

LABEL_MAP = {
    "SUPPORTS": "supports",
    "REFUTES": "refutes",
    "NOT ENOUGH INFO": "neutral",
}
CLASSES = ("supports", "refutes", "neutral")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_fever_record(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Normalise une ligne FEVER (label mappé, texte de preuve concaténé)."""
    label = LABEL_MAP.get(str(raw.get("label", "")).upper())
    if label is None:
        return None
    claim = str(raw.get("claim", "")).strip()
    if not claim:
        return None
    ev_items = raw.get("evidence") or []
    ev_texts: list[str] = []
    ev_ids: list[str] = []
    for idx, item in enumerate(ev_items):
        if isinstance(item, list) and len(item) >= 3:
            page, sent_id, sent_text = str(item[0]), str(item[1]), str(item[2]).strip()
            if sent_text:
                ev_texts.append(sent_text)
                ev_ids.append(f"{page}#{sent_id}")
        elif isinstance(item, str) and item.strip():
            ev_texts.append(item.strip())
            ev_ids.append(f"ev#{idx}")
    return {
        "id": str(raw.get("id", raw.get("original_id", ""))),
        "claim": claim,
        "label": label,
        "evidence_text": " ".join(ev_texts),
        "evidence_ids": ev_ids,
        "evidence_sentences": list(zip(ev_ids, ev_texts, strict=True)),
    }


def load_fever_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parsed = parse_fever_record(json.loads(line))
        if parsed is not None:
            records.append(parsed)
    return records


def stratified_sample(
    records: list[dict[str, Any]],
    per_class: int,
    seed: int,
) -> list[dict[str, Any]]:
    """Échantillonnage stratifié équilibré par classe, déterministe."""
    by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        if rec["evidence_text"]:
            by_label[rec["label"]].append(rec)
    rng = random.Random(seed)
    sample: list[dict[str, Any]] = []
    for lab in CLASSES:
        pool = list(by_label[lab])
        rng.shuffle(pool)
        sample.extend(pool[:per_class])
    rng.shuffle(sample)
    return sample


def evaluate_fever_retrieval(
    test_sample: list[dict[str, Any]],
    k: int = 5,
    seed: int = 42,
    n_boot: int = 1000,
) -> dict[str, Any]:
    """Évalue BM25Index sur le pool de preuves du split test FEVER."""
    verifiable = [
        r for r in test_sample if r["label"] in ("supports", "refutes") and r["evidence_sentences"]
    ]
    dedup: dict[str, Evidence] = {}
    for rec in test_sample:
        for doc_id, text in rec["evidence_sentences"]:
            if doc_id not in dedup:
                dedup[doc_id] = Evidence(doc_id=doc_id, text=text, source="wikipedia_fever")
    corpus = list(dedup.values())
    index = BM25Index(corpus)

    relevant: list[set[str]] = []
    bm25_retrieved: list[list[str]] = []
    rand_retrieved: list[list[str]] = []
    all_doc_ids = [ev.doc_id for ev in corpus]
    rng = random.Random(seed)

    for rec in verifiable:
        relevant.append({doc_id for doc_id, _ in rec["evidence_sentences"]})
        hits = index.search(rec["claim"], k=k)
        bm25_retrieved.append([ev.doc_id for ev in hits])
        rand_retrieved.append(rng.sample(all_doc_ids, min(k, len(all_doc_ids))))

    # Bootstrap apparié sur Recall@5 (BM25 - aléatoire)
    n = len(relevant)
    bm25_r5 = recall_at_k(relevant, bm25_retrieved, k=k)
    rand_r5 = recall_at_k(relevant, rand_retrieved, k=k)
    boot_rng = random.Random(seed)
    diffs: list[float] = []
    if n > 0:
        for _ in range(n_boot):
            idxs = [boot_rng.randrange(n) for _ in range(n)]
            rel_s = [relevant[i] for i in idxs]
            b_s = [bm25_retrieved[i] for i in idxs]
            r_s = [rand_retrieved[i] for i in idxs]
            diffs.append(recall_at_k(rel_s, b_s, k=k) - recall_at_k(rel_s, r_s, k=k))
        diffs.sort()
        ci_low = diffs[int(0.025 * (n_boot - 1))]
        ci_high = diffs[int(0.975 * (n_boot - 1))]
        p_val = sum(d <= 0.0 for d in diffs) / n_boot
    else:
        ci_low = ci_high = 0.0
        p_val = 1.0

    return {
        "n_verifiable_queries": n,
        "corpus_passages": len(corpus),
        "bm25_recall_at_5": bm25_r5,
        "bm25_hit_at_1": hit_at_k(relevant, bm25_retrieved, k=1),
        "bm25_hit_at_5": hit_at_k(relevant, bm25_retrieved, k=k),
        "bm25_mrr": mrr(relevant, bm25_retrieved, k=k),
        "random_recall_at_5": rand_r5,
        "random_mrr": mrr(relevant, rand_retrieved, k=k),
        "bootstrap_bm25_minus_random_r5": {
            "diff": bm25_r5 - rand_r5,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "p_value": p_val,
        },
    }


def _train_eval_tfidf_lr(
    train_records: list[dict[str, Any]],
    test_records: list[dict[str, Any]],
    seeds: tuple[int, ...],
    claim_only: bool = False,
) -> dict[str, Any]:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    def _fmt(r: dict[str, Any]) -> str:
        if claim_only:
            return r["claim"]
        return f"CLAIM: {r['claim']} [SEP] EVIDENCE: {r['evidence_text']}"

    y_test = [r["label"] for r in test_records]
    x_test = [_fmt(r) for r in test_records]

    f1s: list[float] = []
    accs: list[float] = []
    eces: list[float] = []
    briers: list[float] = []
    first_preds: list[str] = []

    for seed in seeds:
        sub = stratified_sample(
            train_records, per_class=min(1000, len(train_records) // 3), seed=seed
        )
        x_tr = [_fmt(r) for r in sub]
        y_tr = [r["label"] for r in sub]
        pipe = Pipeline(
            [
                (
                    "tfidf",
                    FeatureUnion(
                        [
                            (
                                "word",
                                TfidfVectorizer(
                                    ngram_range=(1, 2), max_features=25000, sublinear_tf=True
                                ),
                            ),
                            (
                                "char",
                                TfidfVectorizer(
                                    analyzer="char_wb",
                                    ngram_range=(3, 5),
                                    max_features=25000,
                                    sublinear_tf=True,
                                ),
                            ),
                        ]
                    ),
                ),
                ("clf", LogisticRegression(max_iter=500, C=1.5, random_state=seed)),
            ]
        )
        pipe.fit(x_tr, y_tr)
        preds = list(pipe.predict(x_test))
        probs = pipe.predict_proba(x_test)
        confs = [float(p.max()) for p in probs]
        correct = [int(t == p) for t, p in zip(y_test, preds, strict=True)]

        f1s.append(macro_f1(y_test, preds))
        accs.append(accuracy(y_test, preds))
        eces.append(expected_calibration_error(correct, confs))
        briers.append(brier_score(correct, confs))
        if not first_preds:
            first_preds = preds

    return {
        "seeds": list(seeds),
        "macro_f1_mean": mean(f1s),
        "macro_f1_std": stdev(f1s) if len(f1s) > 1 else 0.0,
        "accuracy_mean": mean(accs),
        "accuracy_std": stdev(accs) if len(accs) > 1 else 0.0,
        "ece_mean": mean(eces),
        "brier_mean": mean(briers),
        "per_seed_macro_f1": {str(s): v for s, v in zip(seeds, f1s, strict=True)},
        "_first_preds": first_preds,
    }


def _evaluate_zero_shot_mdeberta(
    test_records: list[dict[str, Any]],
    model_name: str = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7",
    max_examples: int = 150,
    seed: int = 42,
) -> dict[str, Any]:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    subset = stratified_sample(test_records, per_class=max(1, max_examples // 3), seed=seed)
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_name, torch_dtype=torch.float32
    )
    model.eval()
    id2label = {int(k): v.lower() for k, v in model.config.id2label.items()}

    def _map_nli(raw_lab: str) -> str:
        if "entail" in raw_lab:
            return "supports"
        if "contra" in raw_lab:
            return "refutes"
        return "neutral"

    y_true = [r["label"] for r in subset]
    preds: list[str] = []
    confs: list[float] = []
    batch_size = 16
    with torch.no_grad():
        for i in range(0, len(subset), batch_size):
            batch = subset[i : i + batch_size]
            enc = tokenizer(
                [r["evidence_text"] for r in batch],
                [r["claim"] for r in batch],
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt",
            )
            logits = model(**enc).logits
            probs = torch.softmax(logits, dim=-1)
            for row_probs in probs:
                best_idx = int(torch.argmax(row_probs).item())
                preds.append(_map_nli(id2label[best_idx]))
                confs.append(float(row_probs[best_idx].item()))

    correct = [int(t == p) for t, p in zip(y_true, preds, strict=True)]
    return {
        "model": model_name,
        "n_evaluated": len(subset),
        "macro_f1": macro_f1(y_true, preds),
        "accuracy": accuracy(y_true, preds),
        "ece": expected_calibration_error(correct, confs),
        "brier": brier_score(correct, confs),
    }


def run_fever_benchmark(
    fever_dir: Path = DEFAULT_FEVER_DIR,
    test_per_class: int = 200,
    seeds: tuple[int, ...] = (13, 42, 2026),
    n_boot: int = 1000,
    with_encoder: bool = False,
    encoder_max: int = 150,
) -> dict[str, Any]:
    """Exécute la reproduction FEVER complète (retrieval BM25 + NLI 3 classes)."""
    valid_path = fever_dir / "valid.jsonl"
    test_path = fever_dir / "test.jsonl"
    train_pool = load_fever_jsonl(valid_path)
    test_pool = load_fever_jsonl(test_path)
    test_sample = stratified_sample(test_pool, per_class=test_per_class, seed=42)

    retrieval_res = evaluate_fever_retrieval(test_sample, k=5, seed=42, n_boot=n_boot)

    y_test = [r["label"] for r in test_sample]
    maj_preds = ["neutral"] * len(y_test)
    bronze_preds = [predict_bronze(r["claim"], r["evidence_text"])[0] for r in test_sample]

    tfidf_full = _train_eval_tfidf_lr(train_pool, test_sample, seeds=seeds, claim_only=False)
    tfidf_claim = _train_eval_tfidf_lr(train_pool, test_sample, seeds=seeds, claim_only=True)

    full_preds = tfidf_full.pop("_first_preds")
    claim_preds = tfidf_claim.pop("_first_preds")

    boot_full_vs_bronze = paired_bootstrap_ci(
        y_test, full_preds, bronze_preds, metric_fn=macro_f1, n_boot=n_boot, seed=42
    )
    boot_full_vs_claim = paired_bootstrap_ci(
        y_test, full_preds, claim_preds, metric_fn=macro_f1, n_boot=n_boot, seed=42
    )

    metrics: dict[str, Any] = {
        "n_test_sample": len(test_sample),
        "retrieval": retrieval_res,
        "nli_majority": {
            "macro_f1": macro_f1(y_test, maj_preds),
            "accuracy": accuracy(y_test, maj_preds),
        },
        "nli_bronze_lexical": {
            "macro_f1": macro_f1(y_test, bronze_preds),
            "accuracy": accuracy(y_test, bronze_preds),
        },
        "nli_tfidf_lr_claim_plus_evidence": tfidf_full,
        "nli_ablation_claim_only": tfidf_claim,
        "bootstrap_tfidf_minus_bronze": boot_full_vs_bronze,
        "bootstrap_full_minus_claim_only": boot_full_vs_claim,
    }
    if with_encoder:
        metrics["nli_mdeberta_xnli_zero_shot"] = _evaluate_zero_shot_mdeberta(
            test_sample, max_examples=encoder_max, seed=42
        )

    return {
        "exp_id": "EXP-C-017",
        "lot": "C",
        "task": "fever_benchmark",
        "model": "bm25+bronze+tfidf_lr" + ("+mdeberta_xnli" if with_encoder else ""),
        "split": "fever_test_stratified",
        "date": str(date.today()),
        "dataset": "copenlu/fever_gold_evidence (Thorne et al., NAACL 2018)",
        "sha256": {
            "valid_jsonl": _sha256_file(valid_path),
            "test_jsonl": _sha256_file(test_path),
        },
        "metrics": metrics,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reproduction FEVER (retrieval BM25 + NLI 3 classes)."
    )
    parser.add_argument("--fever-dir", type=Path, default=DEFAULT_FEVER_DIR)
    parser.add_argument("--test-per-class", type=int, default=200)
    parser.add_argument("--n-boot", type=int, default=1000)
    parser.add_argument("--with-encoder", action="store_true")
    parser.add_argument("--encoder-max", type=int, default=150)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    report = run_fever_benchmark(
        fever_dir=args.fever_dir,
        test_per_class=args.test_per_class,
        n_boot=args.n_boot,
        with_encoder=args.with_encoder,
        encoder_max=args.encoder_max,
    )
    out_path = args.out or (
        RESULTS_DIR / f"c_fever_benchmark_{date.today().strftime('%Y%m%d')}.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    m = report["metrics"]
    ret = m["retrieval"]
    print(f"FEVER Benchmark terminé (n_test={m['n_test_sample']}) -> {out_path}")
    print(
        f"  Retrieval BM25 : R@5={ret['bm25_recall_at_5']:.3f} | Hit@1={ret['bm25_hit_at_1']:.3f} "
        f"| MRR={ret['bm25_mrr']:.3f} (aléatoire R@5={ret['random_recall_at_5']:.3f})"
    )
    abl = m["nli_ablation_claim_only"]
    tfidf = m["nli_tfidf_lr_claim_plus_evidence"]
    print(
        f"  NLI macro-F1   : majorité={m['nli_majority']['macro_f1']:.3f} "
        f"| Bronze={m['nli_bronze_lexical']['macro_f1']:.3f} "
        f"| ablation claim-only={abl['macro_f1_mean']:.3f}±{abl['macro_f1_std']:.3f} "
        f"| TF-IDF+LR={tfidf['macro_f1_mean']:.3f}±{tfidf['macro_f1_std']:.3f}"
    )
    if "nli_mdeberta_xnli_zero_shot" in m:
        enc = m["nli_mdeberta_xnli_zero_shot"]
        print(
            f"  mDeBERTa-XNLI  : macro-F1={enc['macro_f1']:.3f} | acc={enc['accuracy']:.3f} "
            f"| ECE={enc['ece']:.3f} (n={enc['n_evaluated']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
