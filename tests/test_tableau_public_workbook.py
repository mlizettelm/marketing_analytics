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
