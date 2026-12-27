"""Optional offline validation of a TWB/TWBX against Tableau's official 26.3 XSD.

The published XSD imports two namespaces without schema locations. Supply
a permissive user-attribute group and the standard xml:base declaration
locally; the Tableau workbook schema itself is otherwise unchanged.
This checks syntactic structure, not Tableau's native rendering.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def validate(path: Path, schema_path: Path) -> None:
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    schema = etree.parse(str(schema_path), parser)
    if schema.getroot().get("version") != "2026.3.0":
        raise ValueError("Use the official Tableau 2026.3.0 workbook XSD")
    namespace = "http://www.w3.org/2001/XMLSchema"
    imports = {
        "http://www.tableausoftware.com/xml/user": (
            '<xs:attributeGroup name="UserAttributes-AG">'
            '<xs:anyAttribute namespace="##targetNamespace" processContents="skip"/>'
            '</xs:attributeGroup>'
        ),
        "http://www.w3.org/XML/1998/namespace": (
            '<xs:attribute name="base" type="xs:anyURI"/>'
        ),
    }
    with TemporaryDirectory() as temp:
        for i, item in enumerate(schema.findall(f"{{{namespace}}}import")):
            name = item.get("namespace")
            if name not in imports:
                raise ValueError(f"Unexpected schema import: {name}")
            location = Path(temp) / f"namespace_{i}.xsd"
            location.write_text(
                f'<xs:schema xmlns:xs="{namespace}" targetNamespace="{name}">'
                f'{imports[name]}</xs:schema>', encoding="utf-8"
            )
            item.set("schemaLocation", str(location))
        validator = etree.XMLSchema(schema)
        if path.suffix.lower() == ".twbx":
            with ZipFile(path) as package:
                if package.testzip() is not None:
                    raise ValueError("Corrupt workbook package")
                names = [name for name in package.namelist() if name.lower().endswith(".twb")]
                if len(names) != 1:
                    raise ValueError("Expected one TWB inside the package")
                doc = etree.fromstring(package.read(names[0]), parser)
        else:
            doc = etree.parse(str(path), parser)
        validator.assertValid(doc)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("workbook", type=Path)
    cli.add_argument("schema", type=Path)
    args = cli.parse_args()
    validate(args.workbook, args.schema)
    print("Tableau 2026.3.0 XSD: valid (0 errors; native rendering not verified)")
