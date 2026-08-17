"""Pinned source-data contract for the Nordic BIM4LCA hero federation.

The publisher does not expose checksums on the landing page.  The expected
checksums below are therefore treated as the experiment contract; acquisition
always records an independently observed checksum as well.
"""

from __future__ import annotations

from dataclasses import dataclass

BIM4LCA_TITLE = "Nordic BIM4LCA Timber Office - Building Permit phase"
BIM4LCA_PUBLISHER = "Nordic Innovation"
BIM4LCA_COPYRIGHT = "\u00a9 2024 Nordic Innovation"
BIM4LCA_LICENSE = "CC BY-SA 4.0"
BIM4LCA_LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
BIM4LCA_LEGALCODE_URL = "https://creativecommons.org/licenses/by-sa/4.0/legalcode.txt"
BIM4LCA_LANDING_URL = (
    "https://www.nordicsustainableconstruction.com/knowledge/2024/august/bim4lca-files"
)
BIM4LCA_REPORT_URL = (
    "https://pub.norden.org/us2024-439/8-bim-models-supporting-the-bim-based-building-lca.html"
)
BIM4LCA_APPENDIX_URL = "https://pub.norden.org/us2024-439/appendix.html"


@dataclass(frozen=True, slots=True)
class ArchiveSpec:
    """One publisher archive pinned by byte count and SHA-256."""

    filename: str
    url: str
    size: int
    sha256: str
    discipline: str


@dataclass(frozen=True, slots=True)
class ExtractedFileSpec:
    """One exact archive member retained in the reproducible snapshot."""

    archive: str
    member: str
    size: int
    sha256: str
    discipline: str
    role: str
    phase: str = "building_permit"

    @property
    def filename(self) -> str:
        return self.member.rsplit("/", maxsplit=1)[-1]


ARCHIVES: tuple[ArchiveSpec, ...] = (
    ArchiveSpec(
        filename="ARCH.zip",
        url=("https://www.nordicsustainableconstruction.com/Media/638593249820446520/ARCH.zip"),
        size=1_579_459_850,
        sha256="025e33fb0c0ce3b7a869f4177a0862918cc987408f4cd34e58a0eabd8d9917c4",
        discipline="architecture",
    ),
    ArchiveSpec(
        filename="STRUCTURAL.zip",
        url=(
            "https://www.nordicsustainableconstruction.com/Media/638615141390369983/STRUCTURAL.zip"
        ),
        size=45_202_774,
        sha256="a13eae2a9b284ce5ef4a7b3e3d7308d1175a8b5a807cdca0fd4fd01b4a0f9f93",
        discipline="structure",
    ),
    ArchiveSpec(
        filename="HVAC.zip",
        url=("https://www.nordicsustainableconstruction.com/Media/638596535832776143/HVAC.zip"),
        size=869_825_296,
        sha256="38bf62c3e3bc933c7fbb768bd15ad4f9580d9448de11ebd76884e5ecc2de36f3",
        discipline="building_services",
    ),
)


# Ancillary-document checksums were independently observed from the verified
# archives on 2026-08-16.  Pinning them catches selective-extraction mistakes,
# including the publisher's literal "Timbere" filename in the HVAC bundle.
EXTRACTED_FILES: tuple[ExtractedFileSpec, ...] = (
    ExtractedFileSpec(
        "ARCH.zip",
        "ARCH/IFC/ARK_NordicLCA_Office_Timber_BuildingPermit_Revit.ifc",
        80_494_660,
        "df2abffbce24e40af83c7fecaccd6ccf0e8c18aa0e9ab1c4f635b25d1fcb02f5",
        "architecture",
        "hero_ifc",
    ),
    ExtractedFileSpec(
        "ARCH.zip",
        "ARCH/IFC/ARK_NordicLCA_Office_Terrain_Timber_BuildingPermit_Revit.ifc",
        2_033_808,
        "4defb5d158fcbd6dc3098c423c153e6fc2778796bda1cf5c4fe33c86199ff39b",
        "site",
        "hero_ifc",
    ),
    ExtractedFileSpec(
        "STRUCTURAL.zip",
        "STRUCTURAL/IFC/STRUC_NordicLCA_Office_Timber_BuildingPermit.ifc",
        2_459_650,
        "3beff5c872c55184e0747e5c5faf17bbb5cd6877d8a26a653c4be98a3bf7c25d",
        "structure",
        "hero_ifc",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/IFC/HVAC_NordicLCA_Office_Timber_BuildingPermit.ifc",
        403_631_472,
        "571151ee41ccb89a83811e3808dc2f424339272136aabd4d2bc73f2b28636ceb",
        "hvac_plumbing_sprinkler",
        "hero_ifc",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/IFC/ELE_NordicLCA_Office_Timber_BuildingPermit.ifc",
        6_253_677,
        "11425d5974688b966799a78491e13d696a702d0e724347e29b976450c3f7d9f4",
        "electrical",
        "hero_ifc",
    ),
    ExtractedFileSpec(
        "ARCH.zip",
        "ARCH/MATERIALS-PRODUCTS/Materials_Office_Timber_BuildingPermit.xlsx",
        35_830,
        "ebe3488490b521e40c36e4ec32952a96bace39f05bde3dcce3ca523a12947a06",
        "architecture",
        "materials_schedule",
    ),
    ExtractedFileSpec(
        "ARCH.zip",
        "ARCH/SPECIFICATIONS/BIM_Specification_ARK_NordicLCA_Office_Timber_BuildingPermit.pdf",
        756_876,
        "f436d26cbed6935ec2f6e3f8910fba33b48f5ed81cb31b64d8b88b2527ba0121",
        "architecture",
        "bim_specification_pdf",
    ),
    ExtractedFileSpec(
        "ARCH.zip",
        "ARCH/SPECIFICATIONS/WORD/BIM_Specification_ARCH_NordicLCA_Office_Timber_BuildingPermit.docx",
        317_369,
        "a8c7ce65533fc8fd5e261cb9ee6011180eaeb2b7bdecce3bf93afe36555c05e2",
        "architecture",
        "bim_specification_docx",
    ),
    ExtractedFileSpec(
        "STRUCTURAL.zip",
        "STRUCTURAL/SPECIFICATIONS/PDF/BIM_Specification_STRUC_NordicLCA_Office_Timber_BuildingPermit.pdf",
        182_546,
        "33735dca10ad4a88585b9ab385ff45be8e8cfbac78b3bcaa9748c350c367ba35",
        "structure",
        "bim_specification_pdf",
    ),
    ExtractedFileSpec(
        "STRUCTURAL.zip",
        "STRUCTURAL/SPECIFICATIONS/WORD/BIM_Specification_STRUC_NordicLCA_Office_Timber_BuildingPermit.docx",
        355_913,
        "f3430581183fc7ec8d49f53e6ba487108656939ff77a76097c83ff2e633d5d8e",
        "structure",
        "bim_specification_docx",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/0_MEP_standardization_2024.pdf",
        413_507,
        "6c3f22337552a9cb0c9f7fe85ebbcb5ad2f7fc282049cc971c8d94dbc79cd693",
        "building_services",
        "finnish_system_nomenclature_pdf",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/0_MEP_standardization_2024.docx",
        1_187_958,
        "efc8ade82fa2dd534e1aa493a92f7102952ee9b021438053fc904812d3d7974d",
        "building_services",
        "finnish_system_nomenclature_docx",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/SPECIFICATIONS/HVAC_NordicLCA_Office_Timbere_BuildingPermit_BIM_Specification.pdf",
        542_819,
        "870989e03fb7a32ac438428fabd7b53e50c486fa3837baddab7ff7e0e4025faa",
        "hvac_plumbing_sprinkler",
        "bim_specification_pdf",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/SPECIFICATIONS/HVAC_NordicLCA_Office_Timbere_BuildingPermit_BIM_Specification.docx",
        751_311,
        "4e47b44ef30a5f238695d8b7f7483dba59ad06c08515532ca974bf65f5a0e96e",
        "hvac_plumbing_sprinkler",
        "bim_specification_docx",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/SPECIFICATIONS/ELE_NordicLCA_Office_Timber_BuildingPermit_BIM_Specification.pdf",
        428_470,
        "afa511bb749bd932f76a4fe272050477ec63ec06ca0dc176025726a57e5ced4e",
        "electrical",
        "bim_specification_pdf",
    ),
    ExtractedFileSpec(
        "HVAC.zip",
        "HVAC/SPECIFICATIONS/ELE_NordicLCA_Office_Timber_BuildingPermit_BIM_Specification.docx",
        532_609,
        "464e8d63770f786b8bbb60f5acc84af34e7e3320816df6de86a1cf2edcdab266",
        "electrical",
        "bim_specification_docx",
    ),
)

ARCHIVE_BY_NAME = {item.filename: item for item in ARCHIVES}
EXTRACTED_BY_MEMBER = {item.member: item for item in EXTRACTED_FILES}
HERO_IFC_FILES = tuple(item for item in EXTRACTED_FILES if item.role == "hero_ifc")
