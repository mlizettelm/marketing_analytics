"""Test the native-source adapter without a Hyper server (structural only)."""
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pandas as pd

from src.tableau_extract_probe import build, reference_data, validate, VERSION, EXTRACT


class ExtractProbeTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({"channel":["Organic"],"impressions":[42],"clicks":[3]})
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.reference = Path(self.temp.name)/"native.twbx"
        root=ET.Element("workbook",version=VERSION,**{"author-id":"private"})
        manifest=ET.SubElement(root,"document-format-change-manifest")
        for flag in ("SheetIdentifierTracking","WindowsPersistSimpleIdentifiers","WorkbookFingerprinting"):
            ET.SubElement(manifest,flag)
        ds=ET.SubElement(ET.SubElement(root,"datasources"),"datasource",
                         name="federated.reference",caption="marketing_actual_monthly",version=VERSION)
        ET.SubElement(ds,"connection",**{"class":"textscan","filename":"marketing_actual_monthly.csv",
                                         "directory":"/Users/example/private"})
        for field,kind,role in (("channel","string","dimension"),("impressions","integer","measure"),
                                ("clicks","integer","measure")):
            ET.SubElement(ds,"column",name=f"[{field}]",datatype=kind,role=role,
                          type="nominal" if role=="dimension" else "quantitative")
        conn=ET.SubElement(ET.SubElement(ds,"extract",enabled="true"),"connection",
                           **{"class":"hyper","dbname":"Data/native.hyper"})
        records=ET.SubElement(conn,"metadata-records")
        for field in self.frame.columns:
            ET.SubElement(ET.SubElement(records,"metadata-record"),"remote-name").text=field
        with ZipFile(self.reference,"w") as archive:
            archive.writestr("native.twb",ET.tostring(root))
            archive.writestr("Data/native.hyper",b"fixture-not-a-real-hyper")

    def test_adapter_and_dashboard(self):
        source,hyper,features=reference_data(self.reference,list(self.frame.columns))
        self.assertEqual(hyper,b"fixture-not-a-real-hyper")
        self.assertEqual(source.find("./extract/connection").get("dbname"),EXTRACT)
        self.assertNotIn("WorkbookFingerprinting",features)
        xml=build(source,features)
        self.assertNotIn(b"/Users/",xml)
        self.assertNotIn(b"author-id",xml)
        validate(xml,self.frame)

    def test_mismatched_columns(self):
        with self.assertRaises(ValueError):
            reference_data(self.reference,["channel","different"])

    def test_missing_zone(self):
        source,_,features=reference_data(self.reference,list(self.frame.columns))
        root=ET.fromstring(build(source,features))
        flow=root.find("./dashboards/dashboard/zones/zone/zone")
        flow.remove(flow.find("zone"))
        with self.assertRaises(ValueError):
            validate(ET.tostring(root),self.frame)


if __name__=="__main__":
    unittest.main()
