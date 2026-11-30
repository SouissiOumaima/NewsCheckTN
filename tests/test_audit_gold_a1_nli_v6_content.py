"""Tests fictifs du controle de contenu Gold A1 V3/V6."""

import importlib.util
import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "scripts" / "audit_gold_a1_nli_v6.py"
)

spec = importlib.util.spec_from_file_location("audit_gold_v6_test", SCRIPT)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

FIELDS = ("claim", "evidence", "claim_lang", "evidence_lang")


class TestV3V6Content(unittest.TestCase):

    def setUp(self):
        # Donnees entierement fictives, sans contenu du corpus.
        self.v3 = {
            "SYNTH-001": {
                "claim": "Exemple fictif A",
                "evidence": "Preuve fictive A",
                "claim_lang": "fr",
                "evidence_lang": "ar",
            }
        }

    def test_contenu_identique(self):
        v6 = {pid: dict(row) for pid, row in self.v3.items()}
        self.assertEqual(
            audit.compare_v3_v6_content(self.v3, v6),
            {field: 0 for field in FIELDS},
        )

    def test_chaque_champ_modifie(self):
        for field in FIELDS:
            with self.subTest(field=field):
                v6 = {pid: dict(row) for pid, row in self.v3.items()}
                v6["SYNTH-001"][field] = "VALEUR_DIFFERENTE"
                attendu = {f: int(f == field) for f in FIELDS}
                self.assertEqual(
                    audit.compare_v3_v6_content(self.v3, v6),
                    attendu,
                )

    def test_quatre_champs_modifies(self):
        v6 = {pid: dict(row) for pid, row in self.v3.items()}
        for field in FIELDS:
            v6["SYNTH-001"][field] = "VALEUR_DIFFERENTE"

        self.assertEqual(
            audit.compare_v3_v6_content(self.v3, v6),
            {field: 1 for field in FIELDS},
        )

    def test_identifiants_differents(self):
        v6 = {"SYNTH-002": dict(self.v3["SYNTH-001"])}
        with self.assertRaises(ValueError):
            audit.compare_v3_v6_content(self.v3, v6)


if __name__ == "__main__":
    unittest.main()
