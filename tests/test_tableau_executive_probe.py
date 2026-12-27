"""Structural tests for the Executive Summary compatibility stage."""
import unittest
from xml.etree import ElementTree as ET

from src.tableau_executive_probe import build,validate,EXTRACT,NAME,COMPACT_METRICS
from src.tableau_workbook import Source
from test_tableau_workbook import fixture


class ExecutiveProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames=fixture()
        source=Source(ET.Element("datasources"),"actual",cls.frames["actual"]).ds
        source.set("version","18.1")
        conn=ET.SubElement(ET.SubElement(source,"extract",enabled="true"),"connection",
                           **{"class":"hyper","dbname":EXTRACT})
        records=ET.SubElement(conn,"metadata-records")
        for name in cls.frames["actual"].columns:
            ET.SubElement(ET.SubElement(records,"metadata-record"),"remote-name").text=name
        cls.xml=build(cls.frames,source,["SheetIdentifierTracking","WindowsPersistSimpleIdentifiers"])

    def test_executive_structure(self):
        validate(self.xml)
        root=ET.fromstring(self.xml)
        self.assertEqual(len(root.findall("./worksheets/worksheet")),12)
        self.assertEqual(root.find("./dashboards/dashboard").get("name"),NAME)

    def test_compact_display_without_changing_raw_fields(self):
        root=ET.fromstring(self.xml)
        columns=root.findall("./datasources/datasource/column")
        formulas=[c.find("calculation").get("formula") for c in columns
                  if c.find("calculation") is not None]
        self.assertEqual(sum(f.endswith(" / 1000000") for f in formulas),4)
        self.assertEqual(sum(f.endswith(" / 1000000000") for f in formulas),2)
        self.assertTrue(any(c.get("caption")=="Impr (M)" for c in columns))
        for sheet in root.findall("./worksheets/worksheet"):
            if " / KPI " in sheet.get("name"):
                runs=sheet.findall(".//customized-label/formatted-text/run")
                self.assertTrue(runs[1].text.startswith("\n"))
        zones=root.find("./dashboards/dashboard/zones")
        kpis=[z for z in zones.iter("zone") if " / KPI " in z.get("name","")]
        tables=[z for z in zones.iter("zone") if z.get("name","").endswith("Performance")]
        self.assertEqual(len(kpis),8)
        self.assertTrue(all(int(z.get("h"))>=11000 for z in kpis))
        self.assertTrue(all(int(z.get("w"))>=58000 for z in tables))
        self.assertEqual(len(COMPACT_METRICS),4)

    def test_missing_table(self):
        root=ET.fromstring(self.xml)
        parent=root.find("worksheets")
        parent.remove(next(s for s in parent if s.get("name").endswith("Campaign Performance")))
        with self.assertRaises(ValueError):
            validate(ET.tostring(root))

    def test_live_source_rejected(self):
        root=ET.fromstring(self.xml)
        root.find(".//extract/connection").set("dbname","invalid.hyper")
        with self.assertRaises(ValueError):
            validate(ET.tostring(root))


if __name__=="__main__":
    unittest.main()
