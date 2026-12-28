"""Verify theme-specific structure without changing the light workbook."""
import unittest
from xml.etree import ElementTree as ET
from src.tableau_dark import build_dark, validate_dark, STATUS, CANVAS, PANEL
from src.tableau_public_workbook import build
from test_tableau_public_workbook import fixture, native_fixture, FLAGS


class DarkWorkbookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames=fixture()
        cls.sources=native_fixture(cls.frames)
        cls.xml=build_dark(cls.frames,cls.sources,FLAGS)
        cls.root=ET.fromstring(cls.xml)

    def test_dark_structure(self):
        report=validate_dark(self.xml,self.frames)
        self.assertEqual(report["dashboards"],10)
        self.assertEqual(report["worksheets"],75)
        self.assertEqual(report["sidebar_percent"],18)
        self.assertTrue(report["native_legends"])

    def test_dark_palette_and_shading(self):
        for sheet in self.root.findall("./worksheets/worksheet"):
            table=sheet.find("table")
            background=table.find("./style/style-rule[@element='table']/format[@attr='background-color']")
            self.assertEqual(background.get("value"),PANEL)
        for dashboard in self.root.findall("./dashboards/dashboard"):
            self.assertTrue(any(f.get("value")==CANVAS for f in dashboard.findall(".//format[@attr='background-color']")))
        chart=self.root.find("./worksheets/worksheet[@name='Channel Performance / Achievement']")
        self.assertIsNotNone(chart)
        color=chart.find(".//encoding[@attr='color']")
        self.assertEqual({m.findtext("bucket").strip('"'):m.get("to") for m in color.findall("map")},STATUS)

    def test_light_is_not_mutated(self):
        light=ET.fromstring(build(self.frames,self.sources,FLAGS))
        self.assertFalse(light.findall(".//zone[@type-v2='color']"))
        self.assertFalse(any(f.get("value")==CANVAS for f in light.findall(".//format[@attr='background-color']")))

    def test_traffic_light_and_control_defaults(self):
        self.assertEqual(STATUS["On Target"], "#00C853")
        self.assertEqual(STATUS["At Risk"], "#FFEB3B")
        self.assertEqual(STATUS["Below Target"], "#FF3030")
        defaults = self.root.findall("./datasources/datasource/style/style-rule/encoding[@attr='color']")
        self.assertTrue(any({m.findtext("bucket").strip('"'):m.get("to") for m in e.findall("map")} == STATUS for e in defaults))
        controls = self.root.findall("./style/style-rule[@element='parameter-ctrl']/format[@attr='background-color']")
        self.assertEqual([c.get("value") for c in controls], [PANEL])

    def test_tableau_2026_schema_regressions(self):
        self.assertFalse(self.root.findall(".//format[@attr='font-color']"))
        for source in self.root.findall("./datasources/datasource"):
            tags=[child.tag for child in source]
            if "column-instance" in tags:
                last=max(i for i,tag in enumerate(tags) if tag=="column-instance")
                for tag in ("extract","layout","style"):
                    if tag in tags:
                        self.assertLess(last,tags.index(tag))

    def test_final_review_layout_and_display_aggregates(self):
        executive=self.root.find("./dashboards/dashboard[@name='Executive Summary']")
        for zones in (executive.find("zones"),executive.find("./devicelayouts/devicelayout/zones")):
            table=zones.find(".//zone[@name='Executive Summary / Channel Performance']")
            self.assertIsNotNone(table)
            self.assertEqual(table.get("fixed-size"),"155")
        objectives=self.root.find("./worksheets/worksheet[@name='Channel Performance / Objectives']")
        dep=next(d for d in objectives.findall("./table/view/datasource-dependencies") if d.get("datasource")!="Parameters")
        for instance in dep.findall("column-instance"):
            self.assertNotEqual(instance.get("derivation"),"Min")
        calculated=[c for c in dep.findall("column") if c.find("calculation") is not None
                    and c.find("calculation").get("formula","").startswith("MIN(")]
        self.assertEqual(len(calculated),7)
        control=self.root.find("./style/style-rule[@element='parameter-ctrl']/format[@attr='color']")
        self.assertEqual(control.get("value"),CANVAS)
