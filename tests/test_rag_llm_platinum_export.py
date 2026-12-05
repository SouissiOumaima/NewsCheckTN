import pytest

from rag_llm import platinum_export as pe


def test_label_normalise_les_etiquettes():
    assert pe.label("vrai") == "VRAI"
    assert pe.label("preuves_insuffisantes") == "PREUVES_INSUFFISANTES"
    assert pe.label("Preuves insuffisantes") == "PREUVES_INSUFFISANTES"
    with pytest.raises(SystemExit):
        pe.label("peut-etre")


def test_article_id():
    assert pe.article_id("tunifact-933-c01") == "tunifact-933"
    assert pe.article_id("dev-c09") == "dev-c09"


def test_rows_for_et_controles():
    payload = {"per_claim": [{"claim_id": "dev-c01", "gold": "vrai", "pred": "faux", "u": 1.0}]}
    rows = pe.rows_for("dev", payload)
    assert rows[0]["reference"] == "VRAI" and rows[0]["prediction"] == "FAUX"
    assert rows[0]["uncertainty"] == "1.000000"
    with pytest.raises(SystemExit):
        pe.rows_for(
            "dev", {"per_claim": [{"claim_id": "x", "gold": "vrai", "pred": "vrai", "u": 1.5}]}
        )


def test_check_refuse_fuite_dev_test():
    rows = pe.rows_for(
        "dev", {"per_claim": [{"claim_id": "tunifact-1-a", "gold": "vrai", "pred": "vrai", "u": 0}]}
    )
    rows += pe.rows_for(
        "test",
        {"per_claim": [{"claim_id": "tunifact-1-b", "gold": "vrai", "pred": "vrai", "u": 0}]},
    )
    with pytest.raises(SystemExit):
        pe.check(rows)
