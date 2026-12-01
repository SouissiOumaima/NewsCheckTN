"""Lot E — Tableau de bord d'évaluation (Streamlit).

Lancer depuis la racine du dépôt :
    streamlit run evaluation/dashboard/app.py

Agrège les fichiers JSON de `evaluation/results/` ainsi que le tableau
récapitulatif de `experiments.md`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st

from evaluation.dashboard.data import (
    compare_result_records,
    extract_language_scores,
    flatten_numeric_metrics,
    load_result_files,
    parse_experiments_table,
    summarize_by_lot,
)

ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = ROOT / "evaluation" / "results"
EXPERIMENTS_PATH = ROOT / "experiments.md"


def _render_metric_chart(title: str, values: dict[str, float]) -> None:
    if not values:
        return
    st.markdown(f"**{title}**")
    st.bar_chart(values)


def main() -> None:
    st.set_page_config(page_title="NewsCheck TN — Évaluation", layout="wide")
    st.title("NewsCheck TN — Tableau de bord d'évaluation")
    st.caption(
        "Suivi consolidé des paliers Bronze, Silver et Gold à partir de "
        "`experiments.md` et des sorties JSON de `evaluation/results/`."
    )

    exp_rows = parse_experiments_table(EXPERIMENTS_PATH)
    records = load_result_files(RESULTS_DIR)

    # Filtres latéraux
    st.sidebar.header("Filtres")
    all_lots = sorted({r["lot"] for r in exp_rows} | {str(r.get("lot", "?")) for r in records})
    selected_lots = st.sidebar.multiselect("Lots", options=all_lots, default=all_lots)
    all_paliers = ["Bronze", "Silver", "Gold", "Autre"]
    selected_paliers = st.sidebar.multiselect("Paliers", options=all_paliers, default=all_paliers)
    query = st.sidebar.text_input("Recherche (ID, tâche, modèle)").strip().lower()

    filtered_exps = [
        r
        for r in exp_rows
        if r["lot"] in selected_lots
        and r["palier"] in selected_paliers
        and (
            not query
            or query in f"{r['id']} {r['task']} {r['config']} {r['result']} {r['decision']}".lower()
        )
    ]
    filtered_records = [
        r
        for r in records
        if str(r.get("lot", "?")) in selected_lots
        and (
            not query
            or query
            in " ".join(
                str(r.get(k, "")) for k in ("exp_id", "task", "model", "_file")
            ).lower()
        )
    ]

    # KPIs d'en-tête
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Expériences consignées", len(filtered_exps))
    c2.metric("Fichiers JSON chargés", len(filtered_records))
    c3.metric(
        "Expériences Gold",
        sum(1 for r in filtered_exps if r["palier"] == "Gold"),
    )
    c4.metric(
        "Expériences Silver",
        sum(1 for r in filtered_exps if r["palier"] == "Silver"),
    )

    tab_overview, tab_results, tab_gold, tab_compare = st.tabs(
        [
            "Vue d'ensemble & Journal",
            "Métriques JSON & Langues",
            "Audit Gold (FEVER, INV, Biais, Calibration)",
            "Comparateur de runs",
        ]
    )

    with tab_overview:
        st.subheader("Répartition des expériences par lot et palier")
        lot_summary = summarize_by_lot(filtered_exps)
        if lot_summary:
            summary_rows = [{"Lot": lot, **counts} for lot, counts in sorted(lot_summary.items())]
            st.dataframe(summary_rows, use_container_width=True)
            _render_metric_chart(
                "Nombre d'expériences par lot",
                {lot: float(counts["total"]) for lot, counts in sorted(lot_summary.items())},
            )
        else:
            st.info("Aucune expérience ne correspond aux filtres sélectionnés.")

        st.subheader("Tableau récapitulatif (`experiments.md`)")
        if filtered_exps:
            st.dataframe(filtered_exps, use_container_width=True)

    with tab_results:
        st.subheader("Scores par langue (FR / AR / TN)")
        lang_rows = extract_language_scores(filtered_records)
        if lang_rows:
            st.dataframe(lang_rows, use_container_width=True)
            by_lang_avg: dict[str, list[float]] = {}
            for row in lang_rows:
                by_lang_avg.setdefault(str(row["lang"]), []).append(float(row["score"]))
            _render_metric_chart(
                "Score moyen par langue (résultats JSON chargés)",
                {lang: sum(vals) / len(vals) for lang, vals in sorted(by_lang_avg.items())},
            )
        else:
            st.info("Aucun résultat JSON contenant `metrics.by_lang` dans `evaluation/results/`.")

        st.subheader("Détail des fichiers JSON (`evaluation/results/`)")
        if not filtered_records:
            st.info("Aucun fichier JSON d'évaluation dans `evaluation/results/` pour ces filtres.")
        for rec in filtered_records:
            exp_name = rec.get("exp_id", rec["_file"])
            label = (
                f"{exp_name} — Lot {rec.get('lot', '?')} · "
                f"{rec.get('task', '?')} ({rec.get('model', '?')})"
            )
            with st.expander(label):
                metrics = rec.get("metrics")
                if isinstance(metrics, dict):
                    flat = flatten_numeric_metrics(metrics)
                    if flat:
                        st.dataframe(
                            [
                                {"métrique": k, "valeur": round(v, 4)}
                                for k, v in sorted(flat.items())
                            ],
                            use_container_width=True,
                        )
                st.json(rec)

    with tab_gold:
        st.subheader("Benchmarks consolidés (FEVER, Robustesse INV, Biais, Calibration)")
        gold_tasks = {
            "fever_benchmark",
            "paraphrase_inv",
            "bias_audit",
            "calibration_audit",
            "gold_robustness_bias",
        }
        gold_records = [r for r in records if str(r.get("task", "")) in gold_tasks]
        if not gold_records:
            st.info(
                "Exécutez `python -m evaluation.fever_benchmark` et "
                "`python -m evaluation.gold_robustness_bias` pour alimenter cet onglet."
            )
        for rec in gold_records:
            st.markdown(f"### {rec.get('exp_id', rec['_file'])} — `{rec.get('task')}`")
            metrics: dict[str, Any] = (
                rec.get("metrics", {}) if isinstance(rec.get("metrics"), dict) else {}
            )
            flat = flatten_numeric_metrics(metrics)
            cols = st.columns(min(4, max(1, len(flat))))
            for idx, (k, v) in enumerate(list(flat.items())[:4]):
                cols[idx].metric(k, f"{v:.3f}")
            st.json(rec)

    with tab_compare:
        st.subheader("Comparaison de deux exécutions JSON")
        metric_records = [r for r in records if isinstance(r.get("metrics"), dict)]
        if len(metric_records) < 2:
            st.info("Au moins deux fichiers JSON contenant un bloc `metrics` sont requis.")
        else:
            labels = [f"{r.get('exp_id', r['_file'])} ({r['_file']})" for r in metric_records]
            idx_a = st.selectbox(
                "Run de référence (A)", range(len(labels)), format_func=lambda i: labels[i], index=0
            )
            idx_b = st.selectbox(
                "Run candidat (B)", range(len(labels)), format_func=lambda i: labels[i], index=1
            )
            diffs = compare_result_records(metric_records[idx_a], metric_records[idx_b])
            if diffs:
                st.dataframe(
                    [
                        {
                            "Métrique": d["metric"],
                            "Run A": round(d["val_a"], 4),
                            "Run B": round(d["val_b"], 4),
                            "Δ (B − A)": round(d["delta"], 4),
                        }
                        for d in diffs
                    ],
                    use_container_width=True,
                )
            else:
                st.warning("Aucune métrique numérique commune entre ces deux fichiers.")


if __name__ == "__main__":
    main()
