from __future__ import annotations

from pathlib import Path

from concordia.ingest.ifc_reader import read_ifc_audit, split_step_arguments

MINIMAL_IFC = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');
FILE_NAME('fixture.ifc','2026-08-16T00:00:00',('tester'),('test'),'test','test','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCBUILDINGSTOREY('0u4wgLe6n0ABVwH6bM4d8X',$,'Level 01',$,$,$,$,$,.ELEMENT.,3.5);
#2=IFCWALL('1u4wgLe6n0ABVwH6bM4d8X',$,'Wall',$,$,$,$,$,$);
#3=IFCDUCTSEGMENT('2u4wgLe6n0ABVwH6bM4d8X',$,'Duct',$,$,$,$,$,.RIGIDSEGMENT.);
#4=IFCPROPERTYSINGLEVALUE('FireRating',$,IFCLABEL('60'),$);
#5=IFCPROPERTYSET('3u4wgLe6n0ABVwH6bM4d8X',$,'Pset_WallCommon',$,(#4));
ENDSEC;
END-ISO-10303-21;
"""


def test_step_argument_splitter_handles_nested_and_escaped_values() -> None:
    values = split_step_arguments("'a,b',(#1,#2),'can''t',$")
    assert values == ["'a,b'", "(#1,#2)", "'can''t'", "$"]


def test_fallback_reader_counts_entities_and_preserves_unknown_geometry(tmp_path: Path) -> None:
    path = tmp_path / "fixture.ifc"
    path.write_text(MINIMAL_IFC, encoding="utf-8")

    audit = read_ifc_audit(path, "architecture", validate_ifcopenshell=False)

    assert audit.schema == "IFC4"
    assert audit.entity_count == 5
    assert audit.entity_counts["IFCBUILDINGSTOREY"] == 1
    assert audit.storeys[0].name == "Level 01"
    assert audit.storeys[0].elevation_m == 3.5
    assert audit.geometry_coverage["status"] == "not_modeled"
    assert audit.parse_status == "partial"
    assert audit.property_set_counts == {"Pset_WallCommon": 1}
    assert audit.property_name_counts == {"FireRating": 1}
