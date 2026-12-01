"""Lot B — Calibration de l'incertitude du système gelé (critère Gold « calibration »).

Mesure seulement : aucune règle ni aucun lexique n'est modifié. Le jeu de test ne règle aucun
paramètre ; la calibration a posteriori (Platt, isotonique) est ajustée sur le pilote seulement et
reste une couche de post-traitement mesurée, hors de `linguistic_analysis/`.

Scores de confiance par texte (définis avant la mesure, voir EXP-B-015) :
- détection (principal) : confiance de factualité c_f = `classify_factuality(...)[1]` des
  phrases candidates, agrégée comme la règle OU de `evaluate_double.predict_text` : **max** sur
  les phrases `is_claim` si le texte est prédit affirmation, **min** sur toutes les candidates
  sinon ; texte sans candidate : c_f de la première phrase ;
- détection (secondaire) : même agrégation sur le champ exposé `ExtractedClaim.confidence`
  (`max(confiance SPO, c_f)`) ;
- modalité (principal) : c_f de la phrase qui a décidé le label (première `is_claim`, sinon
  première candidate, sinon première phrase) ;
- modalité (secondaire) : `certainty` de la même phrase.

Mesures (par mode règles / parseurs, puis par groupe de langue ; groupe < 15 signalé) :
exactitude, confiance moyenne et écart ; ECE à 10 intervalles de même largeur et à 10 intervalles de
même effectif (ex aequo jamais séparés), ou par valeur si le score a moins de 5 valeurs distinctes ;
MCE ; Brier ; AUROC de la confiance pour séparer décisions justes et fausses ; exactitude sélective
à 50 / 70 / 90 % de couverture et AURC (ex aequo départagés en moyenne) ; baselines « confiance =
exactitude globale » et « confiance = 1.0 ». IC bootstrap percentile 95 % (graine 20261015, 1000
tirages, mêmes tirages pour toutes les métriques).

Pilote (`--dev-a`, `--dev-b`) : mêmes mesures contre les textes d'accord (label pour la détection,
modalité pour la modalité) et contre chaque annotateur. Calibration a posteriori de la détection
(Platt avec cibles lissées, isotonique par PAV avec interpolation linéaire et bornes constantes)
ajustée sur les textes d'accord de label du pilote, appliquée au test sans réajustement ;
différence appariée après − avant (graine 42, 2000 tirages). Abstention sous des seuils fixés à
l'avance (0.6 et 0.8).

Contrôles d'entrée : test non vide, textes identiques entre annotations du pilote pour les IDs
communs, pilote et test disjoints par ID et texte (espaces normalisés), au moins un accord de
label pour ajuster les calibrateurs. Refus avant toute mesure en cas d'échec.

Sorties (identifiants, labels et chiffres ; aucun texte) : `calibration.json`, `calibration.md` et,
si matplotlib est disponible, `fig_fiabilite_detection.png`, `fig_fiabilite_modalite.png`,
`fig_risque_couverture.png`. Sans matplotlib, relancer avec `--figures-from calibration.json`
dans un environnement qui l'a.

Usage (depuis la racine du dépôt ; dossier de sortie hors du dépôt) :
    python -X utf8 notebooks/lot_b_linguistic/mesures/calibration.py --gold <test.tsv> \\
        --dev-a <annotateur A> --dev-b <annotateur B> --out-dir <dossier> \\
        [--ids P061-P600] [--dev-ids P01-P60] [--expect-gold-sha256 <empreinte>]
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from linguistic_analysis import evaluate, factuality, modality, preprocessing  # noqa: E402
from linguistic_analysis import evaluate_double as ed  # noqa: E402
from linguistic_analysis.claim_extraction import (  # noqa: E402
    MIN_TOKENS,
    extract_claims_detailed,
)
from normalization.normalize import normalize  # noqa: E402

SEED, RESAMPLES = 20261015, 1000
PAIRED_SEED, PAIRED_RESAMPLES = 42, 2000
N_BINS = 10
COARSE = 5  # moins de 5 valeurs distinctes : ECE par valeur
MIN_GROUP = 15
COVERAGES = (0.5, 0.7, 0.9)
THRESHOLDS = (0.6, 0.8)  # seuils d'abstention fixés avant la mesure
GROUPS = ("fr", "ar", "tn-arabe", "tn-arabizi", "tn-mixte")
TASKS = ("détection", "modalité")
SCORES = {"détection": ("c_f", "champ_confidence"), "modalité": ("c_f", "certainty")}
_A2_GROUP = {"tn-arabic": "tn-arabe", "tn-mixed": "tn-mixte"}
COLORS = {"test": "#2a78d6", "pilote": "#eb6834"}  # palette catégorielle validée, ordre fixe


# ---------------------------------------------------------------------------
# Scores par texte (lecture des sorties existantes, sans rien modifier)
# ---------------------------------------------------------------------------


def text_scores(text: str) -> dict:
    """Décisions de `predict_text` et scores de confiance définis pour EXP-B-015."""
    doc = normalize(text)
    claims = extract_claims_detailed(doc)
    sentences = preprocessing.analyze(doc)
    candidates = [s for s in sentences if len(s.text.split()) >= MIN_TOKENS]
    if len(candidates) != len(claims):
        raise RuntimeError("phrases candidates et affirmations désalignées")
    facts = [factuality.classify_factuality(s) for s in candidates]
    if any(f[0] != c.is_opinion for f, c in zip(facts, claims, strict=True)):
        raise RuntimeError("is_opinion recalculé différent de la sortie du système")
    cf = [f[1] for f in facts]
    claim_idx = [i for i, c in enumerate(claims) if c.is_claim]
    first = factuality.classify_factuality(sentences[0])[1] if sentences else 0.5
    if claim_idx:
        det = max(cf[i] for i in claim_idx)
        det_field = max(claims[i].confidence for i in claim_idx)
    elif claims:
        det = min(cf)
        det_field = min(c.confidence for c in claims)
    else:
        det = det_field = first
    if claims:
        k = claim_idx[0] if claim_idx else 0
        label, mod_cf, certainty = claims[k].modality, cf[k], claims[k].certainty
    else:
        label, certainty, _ = modality.detect_modality(sentences[0])
        mod_cf = first
    return {"is_claim": bool(claim_idx), "modality": label, "lang": doc.lang.value,
            "n_candidates": len(claims),
            "scores": {"détection": {"c_f": det, "champ_confidence": det_field},
                       "modalité": {"c_f": mod_cf, "certainty": certainty}}}


def score_all(items: list[dict], mode: str) -> dict[str, dict]:
    ctx = evaluate.rules_only() if mode == "regles" else contextlib.nullcontext()
    with ctx:
        return {it["id"]: text_scores(it["text"]) for it in items}


# ---------------------------------------------------------------------------
# Métriques (listes `conf` dans [0, 1] et `ok` booléens)
# ---------------------------------------------------------------------------


def bins_equal_width(conf: list[float], k: int = N_BINS) -> list[int]:
    return [min(int(c * k), k - 1) for c in conf]


def bins_equal_mass(conf: list[float], k: int = N_BINS) -> list[int]:
    """k intervalles de même effectif (à peu près) ; les ex aequo ne sont jamais séparés."""
    n = len(conf)
    order = sorted(range(n), key=lambda i: conf[i])
    out = [0] * n
    b, pos = 0, 0
    while pos < n:
        end = pos
        while end < n and conf[order[end]] == conf[order[pos]]:
            end += 1
        for j in range(pos, end):
            out[order[j]] = b
        pos = end
        if pos >= (b + 1) * n / k:
            b += 1
    return out


def bins_by_value(conf: list[float]) -> list[int]:
    values = sorted(set(conf))
    return [values.index(c) for c in conf]


def calibration_table(conf: list[float], ok: list[bool], bins: list[int]) -> list[dict]:
    groups: dict[int, list[int]] = {}
    for i, b in enumerate(bins):
        groups.setdefault(b, []).append(i)
    return [{"bin": b, "n": len(idx), "confiance": sum(conf[i] for i in idx) / len(idx),
             "exactitude": sum(ok[i] for i in idx) / len(idx),
             "min": min(conf[i] for i in idx), "max": max(conf[i] for i in idx)}
            for b, idx in sorted(groups.items())]


def ece_mce(conf: list[float], ok: list[bool], bins: list[int]) -> tuple[float, float]:
    rows = calibration_table(conf, ok, bins)
    n = len(conf)
    ece = sum(r["n"] / n * abs(r["exactitude"] - r["confiance"]) for r in rows)
    mce = max(abs(r["exactitude"] - r["confiance"]) for r in rows)
    return ece, mce


def brier(conf: list[float], ok: list[bool]) -> float:
    return sum((c - o) ** 2 for c, o in zip(conf, ok, strict=True)) / len(conf)


def auroc(conf: list[float], ok: list[bool]) -> float | None:
    """P(confiance juste > confiance fausse), ex aequo comptés 1/2 ; None si une seule classe."""
    pos = sum(ok)
    neg = len(ok) - pos
    if not pos or not neg:
        return None
    order = sorted(range(len(conf)), key=lambda i: conf[i])
    rank_sum, i = 0.0, 0
    while i < len(order):
        j = i
        while j < len(order) and conf[order[j]] == conf[order[i]]:
            j += 1
        avg_rank = (i + 1 + j) / 2
        rank_sum += avg_rank * sum(ok[order[t]] for t in range(i, j))
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def selective_accuracies(conf: list[float], ok: list[bool]) -> list[float]:
    """Exactitude des k décisions les plus confiantes, k = 1..n (ex aequo : moyenne attendue)."""
    n = len(conf)
    order = sorted(range(n), key=lambda i: -conf[i])
    out, done_ok, pos = [], 0.0, 0
    while pos < n:
        end = pos
        while end < n and conf[order[end]] == conf[order[pos]]:
            end += 1
        size = end - pos
        group_ok = sum(ok[order[t]] for t in range(pos, end))
        for r in range(1, size + 1):
            out.append((done_ok + r * group_ok / size) / (pos + r))
        done_ok += group_ok
        pos = end
    return out


def risk_coverage(conf: list[float], ok: list[bool]) -> dict:
    accs = selective_accuracies(conf, ok)
    n = len(accs)
    out = {f"exactitude@{int(c * 100)}": accs[max(1, round(c * n)) - 1] for c in COVERAGES}
    out["aurc"] = sum(1 - a for a in accs) / n
    return out


def _bins(conf: list[float], kind: str) -> list[int]:
    if kind == "largeur":
        return bins_equal_width(conf)
    if kind == "effectif":
        return bins_equal_mass(conf)
    return bins_by_value(conf)


def point_metrics(conf: list[float], ok: list[bool], coarse: bool) -> dict:
    acc = sum(ok) / len(ok)
    mean_conf = sum(conf) / len(conf)
    ece_w, mce_w = ece_mce(conf, ok, _bins(conf, "largeur"))
    ece_m, mce_m = ece_mce(conf, ok, _bins(conf, "valeur" if coarse else "effectif"))
    return {"exactitude": acc, "confiance_moyenne": mean_conf, "écart": mean_conf - acc,
            "ece_largeur": ece_w, "mce_largeur": mce_w, "ece_effectif": ece_m,
            "mce_effectif": mce_m, "brier": brier(conf, ok), "auroc": auroc(conf, ok),
            **risk_coverage(conf, ok)}


def interval(values: list[float]) -> list[float] | None:
    bounds = evaluate._interval(values, evaluate.CONFIDENCE)
    return list(bounds) if bounds else None


def summarize(conf: list[float], ok: list[bool], *, seed: int = SEED,
              resamples: int | None = None) -> dict:
    """Toutes les métriques avec IC bootstrap (mêmes tirages de textes pour toutes)."""
    resamples = RESAMPLES if resamples is None else resamples
    n = len(conf)
    if n == 0:
        return {"n": 0}
    distinct = len(set(conf))
    coarse = distinct < COARSE
    point = point_metrics(conf, ok, coarse)
    rng = random.Random(seed)
    draws: dict[str, list[float]] = {k: [] for k in point}
    for _ in range(resamples):
        idx = [rng.randrange(n) for _ in range(n)]
        m = point_metrics([conf[i] for i in idx], [ok[i] for i in idx], coarse)
        for key, v in m.items():
            if v is not None:
                draws[key].append(v)
    acc = point["exactitude"]
    return {
        "n": n, "valeurs_distinctes": distinct, "grossier": coarse,
        "intervalles_effectif": "par valeur" if coarse else "même effectif",
        "petit_groupe": n < MIN_GROUP,
        "metriques": {k: {"value": v, "ci": interval(draws[k])} for k, v in point.items()},
        "fiabilite": calibration_table(conf, ok, _bins(conf, "largeur")),
        "fiabilite_effectif": calibration_table(
            conf, ok, _bins(conf, "valeur" if coarse else "effectif")),
        "baselines": {
            "constante_exactitude": {"ece": 0.0, "brier": acc * (1 - acc), "auroc": 0.5},
            "constante_1": {"ece": 1 - acc, "brier": 1 - acc, "auroc": 0.5},
        },
    }


def histogram(values: list[float]) -> dict:
    c = Counter(round(v, 3) for v in values)
    return {"valeurs_distinctes": len(c), "grossier": len(c) < COARSE,
            "comptes": {f"{v:.3f}": c[v] for v in sorted(c)}}


# ---------------------------------------------------------------------------
# Calibration a posteriori (réglée sur le pilote seulement)
# ---------------------------------------------------------------------------


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def platt_fit(scores: list[float], ok: list[bool], iterations: int = 100) -> dict:
    """Platt (1999) : p = σ(a·s + b), cibles lissées, Newton avec recherche linéaire."""
    pos = sum(ok)
    neg = len(ok) - pos
    hi, lo = (pos + 1) / (pos + 2), 1 / (neg + 2)
    t = [hi if o else lo for o in ok]

    def loss(a: float, b: float) -> float:
        total = 0.0
        for s, y in zip(scores, t, strict=True):
            p = min(max(_sigmoid(a * s + b), 1e-12), 1 - 1e-12)
            total -= y * math.log(p) + (1 - y) * math.log(1 - p)
        return total

    a, b = 0.0, math.log((pos + 1) / (neg + 1))
    current = loss(a, b)
    for _ in range(iterations):
        ga = gb = haa = hab = hbb = 0.0
        for s, y in zip(scores, t, strict=True):
            p = _sigmoid(a * s + b)
            w = p * (1 - p)
            ga += (p - y) * s
            gb += p - y
            haa += w * s * s
            hab += w * s
            hbb += w
        haa += 1e-9
        hbb += 1e-9
        det = haa * hbb - hab * hab
        if det <= 0 or (abs(ga) < 1e-10 and abs(gb) < 1e-10):
            break
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        step = 1.0
        while step > 1e-10 and loss(a - step * da, b - step * db) > current:
            step /= 2
        if step <= 1e-10:
            break
        a, b = a - step * da, b - step * db
        new = loss(a, b)
        converged = current - new < 1e-12
        current = new
        if converged:
            break
    return {"a": a, "b": b, "n": len(ok), "positifs": pos}


def platt_apply(params: dict, scores: list[float]) -> list[float]:
    return [_sigmoid(params["a"] * s + params["b"]) for s in scores]


def isotonic_fit(scores: list[float], ok: list[bool]) -> dict:
    """Régression isotonique croissante (PAV) sur les valeurs distinctes du score."""
    values = sorted(set(scores))
    blocks = []  # [x_min, x_max, somme, poids]
    for v in values:
        ys = [o for s, o in zip(scores, ok, strict=True) if s == v]
        blocks.append([v, v, float(sum(ys)), float(len(ys))])
        while len(blocks) > 1 and blocks[-2][2] / blocks[-2][3] > blocks[-1][2] / blocks[-1][3]:
            last = blocks.pop()
            blocks[-1][1] = last[1]
            blocks[-1][2] += last[2]
            blocks[-1][3] += last[3]
    xs, ys = [], []
    for v in values:
        blk = next(b for b in blocks if b[0] <= v <= b[1])
        xs.append(v)
        ys.append(blk[2] / blk[3])
    return {"x": xs, "y": ys, "n": len(ok)}


def isotonic_apply(params: dict, scores: list[float]) -> list[float]:
    xs, ys = params["x"], params["y"]
    out = []
    for s in scores:
        if s <= xs[0]:
            out.append(ys[0])
        elif s >= xs[-1]:
            out.append(ys[-1])
        else:
            j = next(i for i in range(1, len(xs)) if xs[i] >= s)
            x0, x1, y0, y1 = xs[j - 1], xs[j], ys[j - 1], ys[j]
            out.append(y0 + (y1 - y0) * (s - x0) / (x1 - x0))
    return out


def paired_calibration(before: list[float], afters: dict[str, list[float]], ok: list[bool],
                       seed: int = PAIRED_SEED, resamples: int | None = None) -> dict:
    """Différence après − avant (ECE largeur, Brier, AUROC), mêmes tirages de textes."""
    resamples = PAIRED_RESAMPLES if resamples is None else resamples
    n = len(ok)

    def metrics(conf: list[float], o: list[bool]) -> dict:
        return {"ece_largeur": ece_mce(conf, o, bins_equal_width(conf))[0],
                "brier": brier(conf, o), "auroc": auroc(conf, o)}

    point = {"avant": metrics(before, ok)} | {k: metrics(v, ok) for k, v in afters.items()}
    diffs: dict[str, dict[str, list[float]]] = {k: {m: [] for m in point["avant"]}
                                                for k in afters}
    rng = random.Random(seed)
    for _ in range(resamples):
        idx = [rng.randrange(n) for _ in range(n)]
        o = [ok[i] for i in idx]
        base = metrics([before[i] for i in idx], o)
        for k, v in afters.items():
            m = metrics([v[i] for i in idx], o)
            for key in m:
                if m[key] is not None and base[key] is not None:
                    diffs[k][key].append(m[key] - base[key])
    out = {"n": n, "seed": seed, "resamples": resamples, "valeurs": point, "differences": {}}
    for k in afters:
        out["differences"][k] = {
            m: {"value": (None if point[k][m] is None or point["avant"][m] is None
                          else point[k][m] - point["avant"][m]),
                "ci": interval(diffs[k][m])}
            for m in point["avant"]}
    return out


# ---------------------------------------------------------------------------
# Abstention à seuil fixé
# ---------------------------------------------------------------------------


def abstention(conf: list[float], ok: list[bool], threshold: float, *, seed: int = SEED,
               resamples: int | None = None) -> dict:
    resamples = RESAMPLES if resamples is None else resamples
    n = len(conf)

    def stats(c: list[float], o: list[bool]) -> dict:
        kept = [x for x, y in zip(o, c, strict=True) if y >= threshold]
        errors = sum(not x for x in o)
        avoided = sum(not x for x, y in zip(o, c, strict=True) if y < threshold)
        lost = sum(x for x, y in zip(o, c, strict=True) if y < threshold)
        return {"taux_abstention": 1 - len(kept) / len(o),
                "exactitude_selective": sum(kept) / len(kept) if kept else None,
                "exactitude_sans_abstention": sum(o) / len(o),
                "erreurs_evitees": avoided / errors if errors else None,
                "justes_perdues": lost / sum(o) if sum(o) else None}

    point = stats(conf, ok)
    rng = random.Random(seed)
    draws: dict[str, list[float]] = {k: [] for k in point}
    for _ in range(resamples):
        idx = [rng.randrange(n) for _ in range(n)]
        for k, v in stats([conf[i] for i in idx], [ok[i] for i in idx]).items():
            if v is not None:
                draws[k].append(v)
    return {"n": n, "seuil": threshold, "petit_groupe": n < MIN_GROUP,
            "n_abstentions": sum(c < threshold for c in conf),
            "n_erreurs": sum(not o for o in ok),
            **{k: {"value": v, "ci": interval(draws[k])} for k, v in point.items()}}


# ---------------------------------------------------------------------------
# Données et déroulé
# ---------------------------------------------------------------------------


def declared_groups(path: Path, ids: list[str]) -> dict[str, str] | None:
    """Groupe déclaré par le jeu (colonnes `langue` et `script`), sinon None."""
    if path.suffix.lower() == ".xlsx":
        return None
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["id"].strip(): r for r in csv.DictReader(f, delimiter="\t")}
    if not rows or not {"langue", "script"} <= set(next(iter(rows.values()))):
        return None
    out = {}
    for i in ids:
        lang, script = rows[i]["langue"].strip(), rows[i]["script"].strip()
        out[i] = lang if lang in ("fr", "ar") else {
            "arabic": "tn-arabe", "arabizi": "tn-arabizi", "mixed": "tn-mixte"}.get(
                script, f"{lang}-{script}")
    return out


def a2_group(pred: dict, text: str) -> str:
    g = ed.group_of(pred["lang"], text)
    return _A2_GROUP.get(g, g)


def records(ids: list[str], golds: dict[str, dict], preds: dict[str, dict],
            groups: dict[str, str]) -> list[dict]:
    """Une ligne par texte : identifiant, groupe, décisions, justesse et scores (aucun texte)."""
    out = []
    for i in ids:
        p, g = preds[i], golds[i]
        out.append({"id": i, "groupe": groups[i],
                    "gold_is_claim": g["is_claim"], "pred_is_claim": p["is_claim"],
                    "gold_modalite": g["modality"], "pred_modalite": p["modality"],
                    "juste": {"détection": g["is_claim"] == p["is_claim"],
                              "modalité": g["modality"] == p["modality"]},
                    "scores": p["scores"]})
    return out


def task_summary(recs: list[dict], task: str, score: str, cfg: dict) -> dict:
    conf = [r["scores"][task][score] for r in recs]
    ok = [r["juste"][task] for r in recs]
    return summarize(conf, ok, seed=cfg["seed"], resamples=cfg["resamples"])


def rc_curve(recs: list[dict], task: str, score: str = "c_f") -> list[list[float]]:
    conf = [r["scores"][task][score] for r in recs]
    ok = [r["juste"][task] for r in recs]
    accs = selective_accuracies(conf, ok)
    n = len(accs)
    return [[(k + 1) / n, 1 - a] for k, a in enumerate(accs)]


def run(gold: Path, dev_a: Path | None = None, dev_b: Path | None = None, *,
        ids: set[str] | None = None, dev_ids: set[str] | None = None,
        modes: tuple[str, ...] = ed.MODES, cfg: dict | None = None) -> dict:
    cfg = cfg or {"seed": SEED, "resamples": RESAMPLES, "paired_seed": PAIRED_SEED,
                  "paired_resamples": PAIRED_RESAMPLES}
    items, problems = ed.read_annotation(gold, ids)
    if problems:
        raise ValueError("gold invalide : " + " ; ".join(problems))
    if not items:
        raise ValueError("gold invalide : aucun texte après filtrage")
    test_ids = [it["id"] for it in items]
    test_gold = {it["id"]: it["gold"] for it in items}
    declared = declared_groups(gold, test_ids)
    out: dict = {"n_test": len(items), "seed": cfg["seed"], "resamples": cfg["resamples"],
                 "paired_seed": cfg["paired_seed"], "paired_resamples": cfg["paired_resamples"],
                 "n_bins": N_BINS, "seuil_grossier": COARSE, "couvertures": list(COVERAGES),
                 "seuils_abstention": list(THRESHOLDS), "groupes_source": (
                     "déclarés par le jeu" if declared else "langue du Lot A2"),
                 "modes": {}}

    pilot = None
    if dev_a and dev_b:
        a_items, pa = ed.read_annotation(dev_a, dev_ids)
        b_items, pb = ed.read_annotation(dev_b, dev_ids)
        if pa or pb:
            raise ValueError("pilote invalide : " + " ; ".join(pa + pb))
        by_a, by_b = {i["id"]: i for i in a_items}, {i["id"]: i for i in b_items}
        common = [i for i in by_a if i in by_b]
        if not common:
            raise ValueError("pilote invalide : aucun identifiant commun entre les annotations")
        def text_key(text):
            return " ".join(text.split())
        different = sum(text_key(by_a[i]["text"]) != text_key(by_b[i]["text"])
                        for i in common)
        if different:
            raise ValueError(f"pilote invalide : {different} textes différents pour un même ID")
        shared_ids = set(test_ids) & set(common)
        test_texts = {text_key(it["text"]) for it in items}
        shared_texts = sum(text_key(by_a[i]["text"]) in test_texts for i in common)
        if shared_ids or shared_texts:
            raise ValueError(
                "pilote et test non séparés : "
                f"{len(shared_ids)} identifiants communs, {shared_texts} textes identiques")
        agree_label = [i for i in common
                       if by_a[i]["gold"]["label"] == by_b[i]["gold"]["label"]]
        agree_mod = [i for i in common
                     if by_a[i]["gold"]["modality"] == by_b[i]["gold"]["modality"]]
        if not agree_label:
            raise ValueError("pilote invalide : aucun accord de label pour ajuster la calibration")
        pilot = {"by_a": by_a, "by_b": by_b, "common": common, "agree_label": agree_label,
                 "agree_mod": agree_mod}
        out["n_pilote"] = {"commun": len(common), "accord_label": len(agree_label),
                           "accord_modalite": len(agree_mod)}

    for mode in modes:
        res: dict = {}
        preds = score_all(items, mode)
        groups = declared or {i: a2_group(preds[i], it["text"])
                              for i, it in zip(test_ids, items, strict=True)}
        recs = records(test_ids, test_gold, preds, groups)
        res["groupes"] = dict(Counter(groups.values()))
        res["controle"] = {
            "detection_exactitude": sum(r["juste"]["détection"] for r in recs) / len(recs),
            "modalite_exactitude": sum(r["juste"]["modalité"] for r in recs) / len(recs)}
        res["distribution"] = {task: {s: histogram([r["scores"][task][s] for r in recs])
                                      for s in SCORES[task]} for task in TASKS}
        res["n_sans_candidate"] = sum(preds[i]["n_candidates"] == 0 for i in test_ids)
        test: dict = {}
        for task in TASKS:
            test[task] = {s: {"tous": task_summary(recs, task, s, cfg)} for s in SCORES[task]}
            for g in GROUPS + tuple(sorted(set(groups.values()) - set(GROUPS))):
                sub = [r for r in recs if r["groupe"] == g]
                if sub:
                    test[task]["c_f"][g] = task_summary(sub, task, "c_f", cfg)
        res["test"] = test
        res["courbe_risque_couverture"] = {task: rc_curve(recs, task) for task in TASKS}

        res["abstention"] = {}
        for task in TASKS:
            res["abstention"][task] = {}
            for t in THRESHOLDS:
                block = {}
                for g in ("tous",) + GROUPS:
                    sub = recs if g == "tous" else [r for r in recs if r["groupe"] == g]
                    if sub:
                        block[g] = abstention([r["scores"][task]["c_f"] for r in sub],
                                              [r["juste"][task] for r in sub], t,
                                              seed=cfg["seed"], resamples=cfg["resamples"])
                res["abstention"][task][f"{t:.1f}"] = block

        if pilot:
            by_a, by_b, common = pilot["by_a"], pilot["by_b"], pilot["common"]
            ppreds = score_all([by_a[i] for i in common], mode)
            pgroups = {i: a2_group(ppreds[i], by_a[i]["text"]) for i in common}
            names = {"A": by_a, "B": by_b}
            prec = {who: records(common, {i: by[i]["gold"] for i in common}, ppreds, pgroups)
                    for who, by in names.items()}
            pr: dict = {"groupes": dict(Counter(pgroups.values()))}
            for task in TASKS:
                agree = set(pilot["agree_label"] if task == "détection" else pilot["agree_mod"])
                pr[task] = {}
                for s in SCORES[task]:
                    pr[task][s] = {
                        "accord": task_summary([r for r in prec["A"] if r["id"] in agree],
                                               task, s, cfg),
                        "A": task_summary(prec["A"], task, s, cfg),
                        "B": task_summary(prec["B"], task, s, cfg)}
            res["pilote"] = pr

            # Calibration a posteriori de la détection : réglée sur l'accord du pilote seulement.
            fit_recs = [r for r in prec["A"] if r["id"] in set(pilot["agree_label"])]
            fit_s = [r["scores"]["détection"]["c_f"] for r in fit_recs]
            fit_ok = [r["juste"]["détection"] for r in fit_recs]
            platt = platt_fit(fit_s, fit_ok)
            iso = isotonic_fit(fit_s, fit_ok)
            before = [r["scores"]["détection"]["c_f"] for r in recs]
            ok = [r["juste"]["détection"] for r in recs]
            after = {"platt": platt_apply(platt, before), "isotonique": isotonic_apply(iso, before)}
            post = paired_calibration(before, after, ok, seed=cfg["paired_seed"],
                                      resamples=cfg["paired_resamples"])
            post["platt"] = platt
            post["isotonique"] = iso
            post["controle_platt_auroc_identique"] = (
                post["valeurs"]["avant"]["auroc"] is not None
                and abs(post["valeurs"]["platt"]["auroc"]
                        - post["valeurs"]["avant"]["auroc"]) < 1e-12)
            post["test_apres"] = {k: summarize(v, ok, seed=cfg["seed"],
                                               resamples=cfg["resamples"])
                                  for k, v in after.items()}
            post["pilote_reglage_dans_echantillon"] = {
                "avant": summarize(fit_s, fit_ok, seed=cfg["seed"], resamples=cfg["resamples"]),
                "platt": summarize(platt_apply(platt, fit_s), fit_ok, seed=cfg["seed"],
                                   resamples=cfg["resamples"]),
                "isotonique": summarize(isotonic_apply(iso, fit_s), fit_ok, seed=cfg["seed"],
                                        resamples=cfg["resamples"])}
            res["a_posteriori"] = post
        res["enregistrements"] = recs
        out["modes"][mode] = res
    return out


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------


def _f(v: float | None, signed: bool = False) -> str:
    if v is None:
        return "—"
    return f"{v:+.3f}" if signed else f"{v:.3f}"


def _ci(d: dict, signed: bool = False) -> str:
    lo_hi = d.get("ci")
    if not lo_hi:
        return _f(d["value"], signed)
    return f"{_f(d['value'], signed)} [{_f(lo_hi[0], signed)} ; {_f(lo_hi[1], signed)}]"


def _summary_rows(label: str, s: dict, extra: str = "") -> list[str]:
    if not s.get("n"):
        return [f"| {label} | 0 |" + " — |" * 10]
    m = s["metriques"]
    flag = " ⚠" if s["petit_groupe"] else ""
    return [f"| {label}{flag}{extra} | {s['n']} | {_ci(m['exactitude'])} | "
            f"{_ci(m['confiance_moyenne'])} | {_ci(m['écart'], True)} | "
            f"{_ci(m['ece_largeur'])} | {_ci(m['ece_effectif'])} | "
            f"{_f(m['mce_largeur']['value'])} | "
            f"{_ci(m['brier'])} | {_ci(m['auroc'])} | {_ci(m['aurc'])} |"]


HEADER = ("| Portée | N | Exactitude | Confiance moy. | Écart (conf − exact.) | ECE largeur | "
          "ECE effectif / valeur | MCE | Brier | AUROC | AURC |",
          "|---|---|---|---|---|---|---|---|---|---|---|")


def to_markdown(out: dict) -> str:
    lines = [f"# Calibration du Lot B (n test = {out['n_test']})", "",
             f"- IC bootstrap percentile 95 %, graine {out['seed']}, {out['resamples']} tirages ; "
             f"différences appariées graine {out['paired_seed']}, {out['paired_resamples']} "
             "tirages.",
             f"- ECE : {out['n_bins']} intervalles ; par valeur si moins de "
             f"{out['seuil_grossier']} valeurs distinctes. ⚠ : moins de {MIN_GROUP} textes.",
             f"- Groupes du test : {out['groupes_source']}."]
    if "n_pilote" in out:
        p = out["n_pilote"]
        lines.append(f"- Pilote : {p['commun']} textes communs, accord label "
                     f"{p['accord_label']}, accord modalité {p['accord_modalite']}.")
    for mode, res in out["modes"].items():
        c = res["controle"]
        lines += ["", f"## Mode {mode}", "",
                  f"Contrôle : exactitude de détection {_f(c['detection_exactitude'])}, de "
                  f"modalité {_f(c['modalite_exactitude'])} ; textes sans phrase candidate : "
                  f"{res['n_sans_candidate']} ; groupes : {res['groupes']}.", "",
                  "### Distribution des scores (test)", "",
                  "| Tâche | Score | Valeurs distinctes | Grossier | Comptes par valeur |",
                  "|---|---|---|---|---|"]
        for task, scores in res["distribution"].items():
            for s, h in scores.items():
                counts = ", ".join(f"{k}: {v}" for k, v in h["comptes"].items())
                lines.append(f"| {task} | {s} | {h['valeurs_distinctes']} | "
                             f"{'oui' if h['grossier'] else 'non'} | {counts} |")
        for task in TASKS:
            lines += ["", f"### Test — {task}", "", *HEADER]
            for s, scopes in res["test"][task].items():
                for scope, summ in scopes.items():
                    lines += _summary_rows(f"{s} / {scope}", summ)
            tous = res["test"][task]["c_f"]["tous"]
            m = tous["metriques"]
            b = tous["baselines"]
            lines += ["", f"Couverture (c_f, tous) : exactitude à 50 % {_ci(m['exactitude@50'])}, "
                      f"70 % {_ci(m['exactitude@70'])}, 90 % {_ci(m['exactitude@90'])}.",
                      f"Baselines : confiance = exactitude → ECE 0, Brier "
                      f"{_f(b['constante_exactitude']['brier'])}, AUROC 0.5 ; confiance = 1.0 → "
                      f"ECE {_f(b['constante_1']['ece'])}, Brier {_f(b['constante_1']['brier'])}, "
                      "AUROC 0.5.", "", "Fiabilité (c_f, tous, intervalles de même largeur) :", "",
                      "| Intervalle | N | Confiance | Exactitude |", "|---|---|---|---|"]
            for r in tous["fiabilite"]:
                lines.append(f"| [{r['bin'] / 10:.1f} ; {(r['bin'] + 1) / 10:.1f}) | {r['n']} | "
                             f"{_f(r['confiance'])} | {_f(r['exactitude'])} |")
        if "pilote" in res:
            lines += ["", "### Pilote réel (P01–P60)", "", *HEADER]
            for task in TASKS:
                for s, golds in res["pilote"][task].items():
                    for who, summ in golds.items():
                        lines += _summary_rows(f"{task} / {s} / {who}", summ)
            post = res["a_posteriori"]
            pl = post["platt"]
            same = "oui" if post["controle_platt_auroc_identique"] else "NON"
            lines += ["", "### Calibration a posteriori de la détection (réglée sur le pilote, "
                      "appliquée au test)", "",
                      f"Platt : a = {pl['a']:+.3f}, b = {pl['b']:+.3f} (n = {pl['n']}) ; "
                      f"isotonique : {len(post['isotonique']['x'])} points. Contrôle AUROC "
                      f"identique avec Platt : {same}.",
                      "", "| Score | ECE largeur | Brier | AUROC |", "|---|---|---|---|"]
            for k, v in post["valeurs"].items():
                lines.append(f"| {k} | {_f(v['ece_largeur'])} | {_f(v['brier'])} | "
                             f"{_f(v['auroc'])} |")
            lines += ["", "| Différence après − avant | ECE largeur | Brier | AUROC |",
                      "|---|---|---|---|"]
            for k, d in post["differences"].items():
                lines.append(f"| {k} | {_ci(d['ece_largeur'], True)} | {_ci(d['brier'], True)} | "
                             f"{_ci(d['auroc'], True)} |")
        lines += ["", "### Abstention à seuil fixé (c_f, test)", "",
                  "| Tâche | Seuil | Portée | N | Abstentions | Exactitude sélective | "
                  "Sans abstention | Erreurs évitées | Justes perdues |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for task, by_t in res["abstention"].items():
            for t, scopes in by_t.items():
                for g, a in scopes.items():
                    flag = " ⚠" if a["petit_groupe"] else ""
                    lines.append(f"| {task} | {t} | {g}{flag} | {a['n']} | "
                                 f"{_ci(a['taux_abstention'])} | "
                                 f"{_ci(a['exactitude_selective'])} | "
                                 f"{_f(a['exactitude_sans_abstention']['value'])} | "
                                 f"{_ci(a['erreurs_evitees'])} | {_ci(a['justes_perdues'])} |")
    return "\n".join(lines) + "\n"


def figures(out: dict, out_dir: Path) -> list[Path]:
    """Diagrammes de fiabilité (détection, modalité) et courbe risque-couverture, mode règles."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    mode = "regles" if "regles" in out["modes"] else next(iter(out["modes"]))
    res = out["modes"][mode]
    style = {"axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#52514e",
             "axes.labelcolor": "#0b0b0b", "xtick.color": "#52514e", "ytick.color": "#52514e",
             "font.size": 10, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"}
    paths = []
    with plt.rc_context(style):
        for task, name in (("détection", "detection"), ("modalité", "modalite")):
            fig, ax = plt.subplots(figsize=(5.2, 5))
            ax.plot([0, 1], [0, 1], color="#52514e", lw=1, ls="--", label="calibration parfaite")
            series = [("test", f"test synthétique (n = {out['n_test']})",
                       res["test"][task]["c_f"]["tous"])]
            if "pilote" in res:
                s = res["pilote"][task]["c_f"]["accord"]
                series.append(("pilote", f"pilote réel, accord (n = {s['n']})", s))
            for key, label, summ in series:
                rows = summ["fiabilite"]
                ax.plot([r["confiance"] for r in rows], [r["exactitude"] for r in rows],
                        color=COLORS[key], lw=2, marker="o", ms=0, label=label)
                ax.scatter([r["confiance"] for r in rows], [r["exactitude"] for r in rows],
                           s=[20 + 2 * r["n"] ** 0.9 for r in rows], color=COLORS[key],
                           edgecolor="#fcfcfb", linewidth=2, zorder=3)
            ax.set_xlim(0.45, 1.02)
            ax.set_ylim(0, 1.02)
            ax.set_xlabel("confiance moyenne de l'intervalle (c_f)")
            ax.set_ylabel("exactitude observée")
            ax.set_title(f"Fiabilité — {task} (mode {mode})", loc="left", fontsize=11)
            ax.grid(color="#e6e5e0", lw=0.6)
            ax.legend(frameon=False, loc="lower right", fontsize=9)
            path = out_dir / f"fig_fiabilite_{name}.png"
            fig.tight_layout()
            fig.savefig(path, dpi=150)
            plt.close(fig)
            paths.append(path)
        fig, ax = plt.subplots(figsize=(6, 4.2))
        for task, color in (("détection", "#2a78d6"), ("modalité", "#eb6834")):
            curve = res["courbe_risque_couverture"][task]
            aurc = res["test"][task]["c_f"]["tous"]["metriques"]["aurc"]["value"]
            ax.plot([c for c, _ in curve], [r for _, r in curve], color=color, lw=2,
                    label=f"{task} (AURC {aurc:.3f})")
        ax.set_xlabel("couverture (part des décisions gardées, les plus confiantes d'abord)")
        ax.set_ylabel("risque (taux d'erreur)")
        ax.set_xlim(0, 1)
        ax.set_ylim(bottom=0)
        ax.set_title(f"Risque-couverture — test synthétique (mode {mode})", loc="left",
                     fontsize=11)
        ax.grid(color="#e6e5e0", lw=0.6)
        ax.legend(frameon=False, fontsize=9)
        path = out_dir / "fig_risque_couverture.png"
        fig.tight_layout()
        fig.savefig(path, dpi=150)
        plt.close(fig)
        paths.append(path)
    return paths


# ---------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Calibration de l'incertitude du Lot B.")
    ap.add_argument("--gold", type=Path, help="jeu de test (format evaluate_double)")
    ap.add_argument("--ids", help="filtre d'identifiants du test, ex. P061-P600")
    ap.add_argument("--dev-a", type=Path, help="pilote, premier annotateur")
    ap.add_argument("--dev-b", type=Path, help="pilote, second annotateur")
    ap.add_argument("--dev-ids", default="P01-P60", help="filtre du pilote (défaut P01-P60)")
    ap.add_argument("--mode", nargs="+", choices=ed.MODES, default=list(ed.MODES))
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--resamples", type=int, default=RESAMPLES)
    ap.add_argument("--paired-seed", type=int, default=PAIRED_SEED)
    ap.add_argument("--paired-resamples", type=int, default=PAIRED_RESAMPLES)
    ap.add_argument("--out-dir", type=Path, required=True, help="dossier hors du dépôt")
    ap.add_argument("--expect-gold-sha256", help="refuse la mesure si l'empreinte du test diffère")
    ap.add_argument("--expect-dev-a-sha256")
    ap.add_argument("--expect-dev-b-sha256")
    ap.add_argument("--figures-from", type=Path,
                    help="dessine seulement les figures à partir d'un calibration.json")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not ed.outside_repo(args.out_dir):
        ap.error("--out-dir doit être hors du dépôt")
    if args.figures_from:
        out = json.loads(args.figures_from.read_text(encoding="utf-8"))
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for p in figures(out, args.out_dir):
            print(f"-> {p}")
        return
    if args.gold is None:
        ap.error("--gold est obligatoire (sauf avec --figures-from)")
    if bool(args.dev_a) != bool(args.dev_b):
        ap.error("--dev-a et --dev-b vont ensemble")
    if args.resamples <= 0 or args.paired_resamples <= 0:
        ap.error("--resamples et --paired-resamples doivent être positifs")
    for path, expected, name in ((args.gold, args.expect_gold_sha256, "test"),
                                 (args.dev_a, args.expect_dev_a_sha256, "pilote A"),
                                 (args.dev_b, args.expect_dev_b_sha256, "pilote B")):
        if path is not None and not path.exists():
            ap.error(f"fichier {name} introuvable")
        if expected and path is not None and _sha(path) != expected.lower():
            ap.exit(2, f"Empreinte du fichier {name} inattendue : {_sha(path)}\n")
    cfg = {"seed": args.seed, "resamples": args.resamples, "paired_seed": args.paired_seed,
           "paired_resamples": args.paired_resamples}
    out = run(args.gold, args.dev_a, args.dev_b,
              ids=ed.id_range(args.ids) if args.ids else None,
              dev_ids=ed.id_range(args.dev_ids) if args.dev_ids else None,
              modes=tuple(args.mode), cfg=cfg)
    out["empreintes"] = {"test": _sha(args.gold)} | (
        {"pilote_a": _sha(args.dev_a), "pilote_b": _sha(args.dev_b)} if args.dev_a else {})
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "calibration.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                                   encoding="utf-8")
    markdown = to_markdown(out)
    (args.out_dir / "calibration.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    try:
        for p in figures(out, args.out_dir):
            print(f"-> {p}")
    except ImportError:
        print("matplotlib absent : figures non produites (relancer avec --figures-from "
              "calibration.json dans un environnement qui l'a).")


if __name__ == "__main__":
    main()
