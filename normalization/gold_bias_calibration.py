"""Lot A2 — Gold, EXP-A2-021 : biais (source, longueur), calibration et abstention.

Complète le palier Gold du Lot A2 sans modifier aucune règle, aucun lexique ni aucun seuil
du pipeline livré (`normalization/normalize.py`, `normalization/resources/arabizi_ngrams.json`) :

  1. Biais par source / registre (commentaires TSAC, affirmations eval_30, presse UD PADT / GSD)
     et par tranche de longueur (1–3, 4–7, 8–15, ≥ 16 mots), avec intervalles de Wilson 95 %.
  2. Calibration de la confiance (ECE, Brier, AUROC) et abstention sélective autour du seuil
     du classifieur arabizi (`arabizi_score`, marges δ ∈ {0.0, 0.5, 1.0, 2.0, 3.0}).
  3. Robustesse INV étendue aux variantes orthographiques arabizi (P11 digrammes ch/sh & ou/u,
     P12 chiffres arabizi remplacés par leurs équivalents latins, P13 élisions/tirets).

Usage (depuis la racine du dépôt) :
    python -X utf8 -m normalization.gold_bias_calibration --out-dir <dossier hors dépôt>

Sorties : effectifs, scores, intervalles et empreintes uniquement (jamais de texte brut).
"""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from normalization.evaluate import DEFAULT_DATASET, REPO, load_examples, scores
from normalization.gold_common import (
    BOOTSTRAP_DRAWS,
    SEED,
    check_file,
    check_out_dir,
    decision_inv,
    git_state,
    paired_bootstrap,
    proportion,
    safe_main,
    sha256_file,
    write_json,
)
from normalization.gold_robustness import DEV_SETS
from normalization.langid import arabizi_score, load_arabizi_model
from normalization.normalize import detect_language, detect_script

EVAL30_SHA = "1d0bcfaa4b2a01fbd428fb18240174e309ac9877dc474a4dc1399e15e9dd34ce"
RAW_LANGID = REPO / "data" / "raw" / "langid"
PADT_TEST = RAW_LANGID / "UD_Arabic-PADT" / "ar_padt-ud-test.conllu"
GSD_TEST = RAW_LANGID / "UD_French-GSD" / "fr_gsd-ud-test.conllu"

LENGTH_BINS: tuple[tuple[str, int, int | None], ...] = (
    ("1-3_mots", 1, 3),
    ("4-7_mots", 4, 7),
    ("8-15_mots", 8, 15),
    ("16+_mots", 16, None),
)
ABSTENTION_MARGINS: tuple[float, ...] = (0.0, 0.5, 1.0, 2.0, 3.0)
_ARABIZI_DIGIT_MAP = str.maketrans({"3": "a", "7": "h", "9": "q", "8": "g", "2": "a", "5": "kh"})


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def read_conllu_sentences(path: Path) -> list[str]:
    """Extrait les lignes `# text = ...` d'un fichier Universal Dependencies (.conllu)."""
    sentences: list[str] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("# text = "):
                sent = line[len("# text = ") :].strip()
                if sent:
                    sentences.append(sent)
    return sentences


def length_bucket(text: str) -> str:
    """Attribue un texte à sa tranche de longueur en nombre de mots."""
    n_words = len(text.split())
    for name, low, high in LENGTH_BINS:
        if n_words >= low and (high is None or n_words <= high):
            return name
    return "1-3_mots"


def expected_calibration_error(
    y_correct: Sequence[int], confidences: Sequence[float], n_bins: int = 10
) -> float:
    """ECE à intervalles réguliers sur [0, 1]."""
    if not y_correct:
        return 0.0
    pairs = list(zip(y_correct, confidences, strict=True))
    n = len(pairs)
    ece = 0.0
    for idx in range(n_bins):
        low = idx / n_bins
        high = (idx + 1) / n_bins
        if idx == n_bins - 1:
            bucket = [(c, p) for c, p in pairs if low <= p <= high]
        else:
            bucket = [(c, p) for c, p in pairs if low <= p < high]
        if not bucket:
            continue
        acc = sum(c for c, _ in bucket) / len(bucket)
        conf = sum(p for _, p in bucket) / len(bucket)
        ece += (len(bucket) / n) * abs(acc - conf)
    return ece


def brier_score(y_correct: Sequence[int], confidences: Sequence[float]) -> float:
    if not y_correct:
        return 0.0
    pairs = list(zip(y_correct, confidences, strict=True))
    return sum((p - c) ** 2 for c, p in pairs) / len(pairs)


def binary_auroc(y_true: Sequence[int], y_scores: Sequence[float]) -> float | None:
    """AUROC exacte (rangs de Mann-Whitney avec ex aequo moyennés)."""
    pairs = list(zip(y_true, y_scores, strict=True))
    pos = [s for y, s in pairs if y == 1]
    neg = [s for y, s in pairs if y == 0]
    if not pos or not neg:
        return None
    wins = 0.0
    for sp in pos:
        for sn in neg:
            if sp > sn:
                wins += 1.0
            elif sp == sn:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def evaluate_length_bias(examples: list[dict[str, str]], min_support: int = 10) -> dict:
    """Mesure exactitude et rappel `tn` par tranche de longueur (Wilson 95 %)."""
    by_bin: dict[str, list[tuple[str, str]]] = {name: [] for name, _, _ in LENGTH_BINS}
    for ex in examples:
        pred = detect_language(ex["text"]).value
        by_bin[length_bucket(ex["text"])].append((ex["lang"], pred))

    report: dict[str, dict] = {}
    interpretable_accs: list[float] = []
    for name, _, _ in LENGTH_BINS:
        pairs = by_bin[name]
        n = len(pairs)
        ok = sum(g == p for g, p in pairs)
        tn_gold = [(g, p) for g, p in pairs if g == "tn"]
        tn_ok = sum(p == "tn" for _, p in tn_gold)
        acc_prop = proportion(ok, n)
        tn_prop = proportion(tn_ok, len(tn_gold))
        interpretable = n >= min_support
        if interpretable and acc_prop["taux"] is not None:
            interpretable_accs.append(acc_prop["taux"])
        report[name] = {
            "n": n,
            "interpretable": interpretable,
            "exactitude": acc_prop,
            "rappel_tn": tn_prop,
        }
    max_gap = (
        round(max(interpretable_accs) - min(interpretable_accs), 4)
        if len(interpretable_accs) >= 2
        else 0.0
    )
    return {"min_support": min_support, "tranches": report, "ecart_max_exactitude": max_gap}


def evaluate_arabizi_calibration_and_abstention(
    latin_examples: list[dict[str, str]],
    margins: Sequence[float] = ABSTENTION_MARGINS,
) -> dict:
    """Calibration (ECE, Brier, AUROC) et abstention sélective du classifieur arabizi."""
    model = load_arabizi_model()
    threshold = float(model["threshold"]) if model is not None else 5.0

    y_bin_tn: list[int] = []
    raw_scores: list[float] = []
    probs_centered: list[float] = []
    y_correct_scored: list[int] = []
    confs_scored: list[float] = []

    n_digit_rule = 0
    n_unscored = 0

    for ex in latin_examples:
        text = ex["text"]
        gold = ex["lang"]
        script = detect_script(text)
        score = arabizi_score(text)
        if script == "arabizi":
            n_digit_rule += 1
        if score is None:
            n_unscored += 1
            continue
        prob_tn = _sigmoid(score - threshold)
        pred = "tn" if score >= threshold else "fr"
        conf = prob_tn if pred == "tn" else (1.0 - prob_tn)
        y_bin_tn.append(1 if gold == "tn" else 0)
        raw_scores.append(score)
        probs_centered.append(prob_tn)
        y_correct_scored.append(1 if pred == gold else 0)
        confs_scored.append(conf)

    auroc_tn = binary_auroc(y_bin_tn, raw_scores)
    auroc_err = binary_auroc(y_correct_scored, confs_scored)

    curve: list[dict] = []
    total = len(latin_examples)
    for margin in margins:
        decided_ok = 0
        decided_n = 0
        tn_decided_ok = 0
        tn_decided_n = 0
        for ex in latin_examples:
            text = ex["text"]
            gold = ex["lang"]
            script = detect_script(text)
            if script == "arabizi":
                pred = "tn"
            else:
                score = arabizi_score(text)
                if score is None or abs(score - threshold) < margin:
                    continue
                pred = "tn" if score >= threshold else "fr"
            decided_n += 1
            if pred == gold:
                decided_ok += 1
            if gold == "tn":
                tn_decided_n += 1
                if pred == "tn":
                    tn_decided_ok += 1
        abstained = total - decided_n
        curve.append(
            {
                "marge_delta": margin,
                "n_total": total,
                "n_decides": decided_n,
                "taux_abstention": round(abstained / total, 4) if total else 0.0,
                "couverture": round(decided_n / total, 4) if total else 0.0,
                "exactitude_selective": round(decided_ok / decided_n, 4) if decided_n else None,
                "rappel_tn_selectif": (
                    round(tn_decided_ok / tn_decided_n, 4) if tn_decided_n else None
                ),
            }
        )

    return {
        "seuil_modele": threshold,
        "n_total": total,
        "n_scores_modele": len(raw_scores),
        "n_regle_chiffres": n_digit_rule,
        "n_non_scores_trop_courts": n_unscored,
        "calibration_sur_scores": {
            "ece": round(expected_calibration_error(y_correct_scored, confs_scored), 4),
            "brier": round(brier_score(y_correct_scored, confs_scored), 4),
            "auroc_tn_vs_fr": round(auroc_tn, 4) if auroc_tn is not None else None,
            "auroc_confiance_juste": round(auroc_err, 4) if auroc_err is not None else None,
        },
        "abstention_selective": curve,
    }


def _p11_digraphs(text: str) -> str:
    """Échange ch ↔ sh et ou ↔ u sur des mots arabizi/latins courants."""
    out = re.sub(r"ch", "__SH__", text, flags=re.IGNORECASE)
    out = re.sub(r"sh", "ch", out, flags=re.IGNORECASE)
    out = out.replace("__SH__", "sh")
    return re.sub(r"ou", "u", out, flags=re.IGNORECASE)


def _p12_digits_to_latin(text: str) -> str:
    """Remplace les chiffres arabizi intralexicaux par des équivalents latins."""
    return re.sub(
        r"(?<=[a-zA-Z])[235789]|[235789](?=[a-zA-Z])",
        lambda m: m.group(0).translate(_ARABIZI_DIGIT_MAP),
        text,
    )


def _p13_elisions(text: str) -> str:
    """Normalise apostrophes et tirets d'élision (`l'`, `d'`, `el-`)."""
    out = re.sub(r"\b([ld])'", r"\1 ", text, flags=re.IGNORECASE)
    return re.sub(r"\bel-", "el ", out, flags=re.IGNORECASE)


ARABIZI_INV_PERTURBATIONS: tuple[tuple[str, str, Callable[[str], str]], ...] = (
    ("P11", "variantes digrammes (ch/sh, ou/u)", _p11_digraphs),
    ("P12", "chiffres arabizi remplacés par lettres latines", _p12_digits_to_latin),
    ("P13", "élisions et tirets espacés (l', d', el-)", _p13_elisions),
)


def evaluate_arabizi_orthographic_inv(
    latin_examples: list[dict[str, str]],
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = SEED,
) -> dict:
    """Robustesse INV étendue aux variantes orthographiques arabizi (règle §5)."""
    texts = [ex["text"] for ex in latin_examples]
    golds = [ex["lang"] for ex in latin_examples]
    before = [detect_language(t).value for t in texts]

    results: dict[str, dict] = {}
    for code, desc, fn in ARABIZI_INV_PERTURBATIONS:
        perturbed = [fn(t) for t in texts]
        changed_idx = [i for i, (a, b) in enumerate(zip(texts, perturbed, strict=True)) if a != b]
        after = [detect_language(t).value for t in perturbed]
        flips = sum(before[i] != after[i] for i in changed_idx)
        n_app = len(changed_idx)
        entry: dict = {
            "description": desc,
            "bascule": proportion(flips, n_app),
            "decision": decision_inv(flips, n_app),
        }
        if n_app > 0:
            entry["scores_sur_applicables"] = paired_bootstrap(
                [golds[i] for i in changed_idx],
                [before[i] for i in changed_idx],
                [after[i] for i in changed_idx],
                draws=draws,
                seed=seed,
            )
        results[code] = entry
    return results


def evaluate_source_bias(
    eval30: list[dict[str, str]],
    tsac_ar: list[dict[str, str]],
    tsac_lat: list[dict[str, str]],
    padt_path: Path = PADT_TEST,
    gsd_path: Path = GSD_TEST,
) -> dict:
    """Compare les performances et fausses alertes par source / registre."""
    sources: dict[str, dict] = {}

    for name, rows, register in (
        ("eval_30", eval30, "affirmations_multilingues"),
        ("tsac_arabe", tsac_ar, "reseaux_sociaux_arabe"),
        ("tsac_latin", tsac_lat, "reseaux_sociaux_latin"),
    ):
        preds = [detect_language(ex["text"]).value for ex in rows]
        sc = scores(rows, preds, "lang")
        ok = sum(ex["lang"] == p for ex, p in zip(rows, preds, strict=True))
        sources[name] = {
            "registre": register,
            "n": len(rows),
            "exactitude": proportion(ok, len(rows)),
            "macro_f1": round(sc["macro_f1"], 4),
        }

    for name, path, expected_lang, register in (
        ("ud_padt_test", padt_path, "ar", "presse_arabe_standard"),
        ("ud_french_gsd_test", gsd_path, "fr", "presse_web_francais"),
    ):
        if not path.is_file():
            sources[name] = {"registre": register, "present": False}
            continue
        sents = read_conllu_sentences(path)
        preds = [detect_language(s).value for s in sents]
        false_tn = sum(p == "tn" for p in preds)
        exact_ok = sum(p == expected_lang for p in preds)
        sources[name] = {
            "registre": register,
            "present": True,
            "sha256": sha256_file(path),
            "n": len(sents),
            "fausses_alertes_tn": proportion(false_tn, len(sents)),
            "exactitude_langue_attendue": proportion(exact_ok, len(sents)),
        }

    return sources


def run_all(out_dir: Path | None = None, draws: int = BOOTSTRAP_DRAWS, seed: int = SEED) -> dict:
    """Lance l'audit complet EXP-A2-021 avec contrôle des empreintes SHA-256."""
    eval30_sha = check_file("eval_30", DEFAULT_DATASET, EVAL30_SHA)
    ar_path, ar_expected = DEV_SETS["arabe"]
    lat_path, lat_expected = DEV_SETS["latin"]
    ar_sha = check_file("dev_arabe", ar_path, ar_expected)
    lat_sha = check_file("dev_latin", lat_path, lat_expected)

    eval30 = load_examples(DEFAULT_DATASET)
    tsac_ar = load_examples(ar_path)
    tsac_lat = load_examples(lat_path)

    payload = {
        "exp_id": "EXP-A2-021",
        "lot": "A2",
        "git": git_state(),
        "graine": seed,
        "tirages_bootstrap": draws,
        "empreintes": {
            "eval_30": eval30_sha,
            "dev_arabe": ar_sha,
            "dev_latin": lat_sha,
        },
        "biais_par_source": evaluate_source_bias(eval30, tsac_ar, tsac_lat),
        "biais_par_longueur": {
            "tsac_arabe": evaluate_length_bias(tsac_ar),
            "tsac_latin": evaluate_length_bias(tsac_lat),
            "eval_30": evaluate_length_bias(eval30, min_support=5),
        },
        "calibration_et_abstention_arabizi": evaluate_arabizi_calibration_and_abstention(tsac_lat),
        "robustesse_orthographique_arabizi": evaluate_arabizi_orthographic_inv(
            tsac_lat, draws=draws, seed=seed
        ),
    }

    if out_dir is not None:
        checked = check_out_dir(out_dir)
        out_path = write_json(checked, "exp_a2_021_biais_calibration", payload)
        payload["_json_ecrit"] = str(out_path)

    return payload


def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Lot A2 Gold (EXP-A2-021) : biais source/longueur, calibration, abstention."
    )
    parser.add_argument("--out-dir", type=Path, default=None, help="Dossier JSON hors dépôt.")
    parser.add_argument("--draws", type=int, default=BOOTSTRAP_DRAWS)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    res = run_all(out_dir=args.out_dir, draws=args.draws, seed=args.seed)
    print("EXP-A2-021 — Biais (source, longueur), calibration et abstention (Lot A2 Gold)")
    print("Sources / registres :")
    for name, info in res["biais_par_source"].items():
        if "macro_f1" in info:
            acc = info["exactitude"]["taux"]
            f1 = info["macro_f1"]
            print(f"  {name:20s} n={info['n']:4d} | acc={acc:.4f} | macro-F1={f1:.4f}")
        elif info.get("present"):
            fa = info["fausses_alertes_tn"]
            print(
                f"  {name:20s} n={info['n']:4d} | fausses_alertes_tn={fa['k']}/{fa['n']} "
                f"({fa['taux']:.4f}, Wilson [{fa['wilson_bas']:.4f}; {fa['wilson_haut']:.4f}])"
            )
    print("Biais par longueur (écart max exactitude) :")
    for ds_name, info in res["biais_par_longueur"].items():
        print(f"  {ds_name:12s} écart_max={info['ecart_max_exactitude']:.4f}")
        for tname, tinfo in info["tranches"].items():
            acc = tinfo["exactitude"]["taux"]
            rtn = tinfo["rappel_tn"]["taux"]
            acc_s = f"{acc:.3f}" if acc is not None else "n/a"
            rtn_s = f"{rtn:.3f}" if rtn is not None else "n/a"
            print(
                f"    {tname:10s} n={tinfo['n']:3d} | acc={acc_s} | rappel_tn={rtn_s} "
                f"| interp={tinfo['interpretable']}"
            )
    cal = res["calibration_et_abstention_arabizi"]
    c = cal["calibration_sur_scores"]
    print(
        f"Calibration arabizi (n_scores={cal['n_scores_modele']}/{cal['n_total']}) : "
        f"ECE={c['ece']:.4f} | Brier={c['brier']:.4f} "
        f"| AUROC(tn/fr)={c['auroc_tn_vs_fr']} | AUROC(conf)={c['auroc_confiance_juste']}"
    )
    print("Abstention sélective (marges δ autour du seuil) :")
    for row in cal["abstention_selective"]:
        print(
            f"  δ={row['marge_delta']:.1f} | couv={row['couverture']:.3f} "
            f"| abst={row['taux_abstention']:.3f} | acc_sel={row['exactitude_selective']} "
            f"| rappel_tn_sel={row['rappel_tn_selectif']}"
        )
    print("Robustesse orthographique arabizi (INV étendue) :")
    for code, info in res["robustesse_orthographique_arabizi"].items():
        b = info["bascule"]
        print(
            f"  {code} ({info['description']}) : {b['k']}/{b['n']} ({b['taux']}) "
            f"Wilson [{b['wilson_bas']}; {b['wilson_haut']}] -> {info['decision']}"
        )


def main() -> None:
    safe_main(_cli)


if __name__ == "__main__":
    main()
