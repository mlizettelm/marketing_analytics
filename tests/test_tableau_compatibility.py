"""Regression checks for the native-version Tableau compatibility probe."""
import unittest
from xml.etree import ElementTree as ET

import pandas as pd

from src.tableau_compatibility import FEATURES, NATIVE_VERSION, build, validate


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({"year": [2024], "channel": ["Paid Search"],
                                   "impressions": [42]})
        self.xml = build(self.frame)

    def test_native_probe(self):
        validate(self.xml, self.frame)
        root = ET.fromstring(self.xml)
        self.assertEqual(root.get("version"), NATIVE_VERSION)
        self.assertEqual([c.tag for c in root.find("document-format-change-manifest")],
                         list(FEATURES))
        self.assertEqual(len(root.findall("./worksheets/worksheet")),1)
        self.assertEqual(len(root.findall("./dashboards/dashboard")),0)

    def test_missing_feature_flag(self):
        root = ET.fromstring(self.xml)
        root.find("document-format-change-manifest").clear()
        with self.assertRaises(ValueError):
            validate(ET.tostring(root), self.frame)

    def test_broken_shelf(self):
        root = ET.fromstring(self.xml)
        root.find("./worksheets/worksheet/table/cols").text = "[Unknown].[field]"
        with self.assertRaises(ValueError):
            validate(ET.tostring(root), self.frame)


if __name__ == "__main__":
    unittest.main()
