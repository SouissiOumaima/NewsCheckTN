import pytest

from rag_llm import platinum_export as pe

G = {"dev-c01": "dev-ev001+dev-ev002"}


def test_label_normalise_les_etiquettes():
    assert pe.label("vrai") == "VRAI"
    assert pe.label("preuves_insuffisantes") == "PREUVES_INSUFFISANTES"
    assert pe.label("Preuves insuffisantes") == "PREUVES_INSUFFISANTES"
    with pytest.raises(SystemExit):
        pe.label("peut-etre")


def test_article_groups_regroupe_par_article_reel():
    claims = [
        {"claim_id": "tf-c01", "gold_doc_ids": ["tunifact-698-s0005", "tunifact-698-s0006"]},
        {"claim_id": "tf-c06", "gold_doc_ids": ["tunifact-698-s0007"]},
        {"claim_id": "tf-c13", "gold_doc_ids": []},
        {"claim_id": "dev-c01", "gold_doc_ids": ["dev-ev001", "dev-ev002"]},
        {"claim_id": "dev-c02", "gold_doc_ids": ["dev-ev002", "dev-ev001"]},
    ]
    g = pe.article_groups(claims)
    assert g["tf-c01"] == g["tf-c06"] == "tunifact-698"
    assert g["tf-c13"] == "sans-preuve:tf-c13"
    assert g["dev-c01"] == g["dev-c02"] == "dev-ev001+dev-ev002"


def test_article_id_hors_sujet_et_inconnu():
    assert pe.article_id("dev-hs03", {}) == "hors-sujet:dev-hs03"
    with pytest.raises(SystemExit):
        pe.article_id("inconnu", {})


def test_rows_for_et_controles():
    payload = {"per_claim": [{"claim_id": "dev-c01", "gold": "vrai", "pred": "faux", "u": 1.0}]}
    rows = pe.rows_for("dev", payload, G)
    assert rows[0]["article_id"] == "dev-ev001+dev-ev002"
    assert rows[0]["reference"] == "VRAI" and rows[0]["prediction"] == "FAUX"
    with pytest.raises(SystemExit):
        bad = {"per_claim": [{"claim_id": "dev-c01", "gold": "vrai", "pred": "vrai", "u": 1.5}]}
        pe.rows_for("dev", bad, G)


def test_check_refuse_fuite_dev_test():
    one = {"per_claim": [{"claim_id": "a", "gold": "vrai", "pred": "vrai", "u": 0}]}
    two = {"per_claim": [{"claim_id": "b", "gold": "vrai", "pred": "vrai", "u": 0}]}
    rows = pe.rows_for("dev", one, {"a": "tunifact-1"}) + pe.rows_for(
        "test", two, {"b": "tunifact-1"}
    )
    with pytest.raises(SystemExit):
        pe.check(rows)


def test_groupes_des_vrais_fichiers():
    test = pe.load_groups("test")
    assert len(test) == 21
    assert len(set(test.values())) == 9  # 6 articles TuniFact + 3 inventées
    dev = pe.load_groups("dev")
    assert len(dev) == 20 and not set(dev.values()) & set(test.values())
