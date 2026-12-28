"""Structural tests; fixture bytes are not real Hyper extracts."""
import copy
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from src.tableau_public_workbook import (DATASETS, VERSION, Workbook, build, el,
                                         extract_path, load_native_references, validate)
from test_tableau_workbook import fixture

FLAGS = ["SheetIdentifierTracking", "WindowsPersistSimpleIdentifiers"]


def native_fixture(frames):
    builder = Workbook(frames)
    sources = {}
    for key, source in builder.sources.items():
        ds = copy.deepcopy(source.ds)
        for c in ds.findall("column"):
            if c.find("calculation") is not None:
                ds.remove(c)
        ext = el(ds, "extract", enabled="true")
        conn = el(ext, "connection", dbname=extract_path(key))
        conn.set("class", "hyper")
        conn.append(copy.deepcopy(ds.find(".//metadata-records")))
        sources[key] = ds
    return sources


class PublicWorkbookTests(unittest.TestCase):
    def setUp(self):
        self.frames = fixture()
        self.sources = native_fixture(self.frames)

    def test_full_structure(self):
        xml = build(self.frames, self.sources, FLAGS)
        self.assertEqual(validate(xml, self.frames), {
            "dashboards": 10, "worksheets": 75, "extracts": 4, "automatic_size": True})
        root = ET.fromstring(xml)
        for s in root.findall("./worksheets/worksheet"):
            if s.get("name").startswith(("Marketing Insights /", "Channel Performance /")):
                deps = s.find(".//datasource-dependencies[@datasource='Parameters']")
                self.assertEqual({c.get("caption") for c in deps.findall("column")},
                                 {"Start Month", "End Month"})

    def test_native_text_numeric_casts(self):
        # Reproduce Tableau Public's actual CSV type inference for sparse
        # social metrics: physical text, logical numeric measure.
        fields = ("shares", "paid_social_spend_cents", "paid_social_interactions",
                  "likes", "interactions", "comments")
        source = self.sources["actual"]
        for field in fields:
            col = source.find(f"column[@name='[{field}]']")
            col.set("datatype", "string")
            col.set("role", "dimension")
            col.set("type", "nominal")
            for rec in source.findall(".//metadata-record"):
                if rec.findtext("remote-name") == field:
                    rec.find("local-type").text = "string"
        xml = build(self.frames, self.sources, FLAGS)
        validate(xml, self.frames)
        root = ET.fromstring(xml)
        actual = root.find(f"./datasources/datasource[@name='{source.get('name')}']")
        for field in fields:
            raw = actual.find(f"column[@name='[{field}]']")
            self.assertEqual((raw.get("datatype"), raw.get("role")), ("string", "dimension"))
            proxies = [c for c in actual.findall("column")
                       if c.find("calculation") is not None
                       and c.find("calculation").get("formula") == f"FLOAT([{field}])"]
            self.assertEqual(len(proxies), 1)
            proxy = proxies[0]
            self.assertEqual((proxy.get("datatype"), proxy.get("role")), ("real", "measure"))
            for c in actual.findall("column"):
                calc = c.find("calculation")
                if calc is not None and c is not proxy:
                    self.assertNotIn(f"[{field}]", calc.get("formula"))
            # Worksheet dependencies must include both the raw field and proxy.
            for dep in root.findall(".//datasource-dependencies"):
                if dep.find(f"column[@name='{proxy.get('name')}']") is not None:
                    self.assertIsNotNone(dep.find(f"column[@name='[{field}]']"))

    def test_native_references_and_missing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.twbx"
            root = ET.Element("workbook", version=VERSION)
            manifest = el(root, "document-format-change-manifest")
            for flag in FLAGS:
                el(manifest, flag)
            ds = el(root, "datasources")
            for source in self.sources.values():
                ds.append(source)
            with ZipFile(path, "w") as z:
                z.writestr("reference.twb", ET.tostring(root))
                for key in DATASETS:
                    z.writestr(extract_path(key), b"fixture-only")
            sources, extracts, flags = load_native_references([path], self.frames)
            self.assertEqual(set(sources), set(DATASETS))
            self.assertEqual(set(extracts), set(DATASETS))
            self.assertEqual(flags, FLAGS)
            ds.remove(self.sources["campaign"])
            with ZipFile(path, "w") as z:
                z.writestr("reference.twb", ET.tostring(root))
                for key in DATASETS:
                    z.writestr(extract_path(key), b"fixture-only")
            with self.assertRaisesRegex(ValueError, "Missing native extracts"):
                load_native_references([path], self.frames)
