import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from license_rules import AUTO, PENDING, REJECT, classify_license, credit_line, decide  # noqa: E402


class ClassifyLicenseTest(unittest.TestCase):
    def check(self, name, family, decision):
        r = classify_license(name)
        self.assertEqual((r["family"], r["decision"]), (family, decision), name)

    def test_allowed(self):
        self.check("CC BY 4.0", "cc-by", AUTO)
        self.check("CC BY-SA 3.0", "cc-by-sa", AUTO)
        self.check("CC-BY-SA-4.0", "cc-by-sa", AUTO)
        self.check("CC BY-ND 2.0", "cc-by-nd", AUTO)
        self.check("CC0", "cc0", AUTO)
        self.check("Public domain", "pd", AUTO)
        self.check("PD-US", "pd", AUTO)

    def test_rejected(self):
        self.check("CC BY-NC 4.0", "nc", REJECT)
        self.check("CC BY-NC-SA 2.0", "nc", REJECT)
        self.check("GFDL", "gfdl", REJECT)
        self.check("", "unknown", REJECT)
        self.check(None, "unknown", REJECT)
        self.check("Fair use", "nonfree", REJECT)
        self.check("Some custom license", "other", REJECT)

    def test_flags(self):
        self.assertTrue(classify_license("CC BY-ND 4.0")["noDerivatives"])
        self.assertTrue(classify_license("CC BY-SA 4.0")["shareAlike"])


class DecideTest(unittest.TestCase):
    def test_auto_only_when_verified_entity(self):
        lic = classify_license("CC BY 4.0")
        self.assertEqual(decide(lic, restrictions="", entity_verified=True, entity_type="person")[0], AUTO)
        self.assertEqual(decide(lic, restrictions="", entity_verified=False, entity_type="person")[0], PENDING)
        self.assertEqual(decide(lic, restrictions="", entity_verified=True, entity_type="topic")[0], PENDING)

    def test_restrictions_need_review(self):
        lic = classify_license("CC BY-SA 4.0")
        self.assertEqual(decide(lic, restrictions="personality", entity_verified=True, entity_type="person")[0], PENDING)

    def test_reject_wins(self):
        lic = classify_license("CC BY-NC 4.0")
        self.assertEqual(decide(lic, restrictions="", entity_verified=True, entity_type="place")[0], REJECT)


class CreditTest(unittest.TestCase):
    def test_credit(self):
        s = credit_line({"author": "Taro", "licenseName": "CC BY-SA 4.0", "modified": True})
        self.assertIn("Taro", s)
        self.assertIn("CC BY-SA 4.0", s)
        self.assertIn("トリミングあり", s)


if __name__ == "__main__":
    unittest.main()
