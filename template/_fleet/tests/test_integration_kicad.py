import shutil
from pathlib import Path

import pytest

from pedalfleet import apply as applymod
from pedalfleet import kicadcli
from pedalfleet.discover import Project, project_from_path
from pedalfleet.paths import KICAD_CLI_DEFAULT, TEMPLATES_ROOT
from tests.helpers import add_footprints, footprint_block, write_project

SCHWELL = Path.home() / "Documents" / "repos" / "fx-Schwell"
pytestmark = pytest.mark.skipif(not KICAD_CLI_DEFAULT.exists(), reason="needs kicad-cli")

# Every audio and DC jack footprint on the fleet's boards (survey of 2026-12-15).
JACKS = {
    "J102": "Effects_Footprints:Neutrik_NMJ6HCD2",
    "J3": "Connector_Audio:Jack_6.35mm_Neutrik_NMJ6HCD2_Horizontal",
    "J1": "Audio_Module:NYS215",
    "J2=IN1": "ProPrj_125B Jacks Simple_2025-04-26:JACK 6.35 STEREO (PJ-602B) TAYDA",
    "J104": "Connector_BarrelJack:BarrelJack_Wuerth_6941xx301002",
    "J11": "ProPrj_125B Jacks Simple_2025-04-26:TAYDA 2.1MM A-4118",
}
# What else carries a J reference there.
OTHER_CONNECTORS = {
    "J7": "Connector_PinHeader_1.27mm:PinHeader_2x07_P1.27mm_Vertical",
    "J4": "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical",
    "J101": "Connector_PinSocket_2.54mm:PinSocket_1x08_P2.54mm_Vertical",
    "J106": "Backpack_Pedal:Footswitch_Smallfoot_v1",
    "J5": "Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical",
    "J105": "Connector_USB:USB_C_Receptacle_GCT_USB4085",
    "J302": "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical",
    "JP1": "Jumper:SolderJumper-2_P1.3mm_Bridged_Pad1.0x1.5mm",
}


def copy_of(source: Project, directory: Path) -> Project:
    """The project and board files without their rules: what the kit gets stamped into."""
    for path in (source.pro, source.pcb):
        shutil.copy2(path, directory / path.name)
    return Project((directory / source.pro.name).resolve(), source.kind)


@pytest.fixture
def schwell(tmp_path):
    if not (SCHWELL / "fx-Schwell.kicad_pcb").exists():
        pytest.skip("needs fx-Schwell")
    return copy_of(project_from_path(SCHWELL / "fx-Schwell.kicad_pro"), tmp_path)


def stamp(project, kit):
    applymod.apply_project(project, kit, applymod.ApplyOptions(commands=[]))


def drc(project):
    return kicadcli.run_drc(KICAD_CLI_DEFAULT, project.pcb, project.dir / "report.json")


def overlaps(report) -> set:
    """The pairs of references reported as courtyards_overlap."""
    return {frozenset(item["description"].removeprefix("Footprint ") for item in violation["items"])
            for violation in report["violations"] if violation["type"] == "courtyards_overlap"}


def test_kit_removes_pot_and_jack_noise(schwell, kit):
    silk = {"silk_edge_clearance", "silk_over_copper", "silk_overlap", "text_height"}
    pots_and_jacks = r"\b(RV\d+|J10[234])\b"  # input, output and DC jack; headers keep their reports
    first = drc(schwell)
    before = kicadcli.summarize(first)
    # Gauge the noise the kit targets, not KiCad's raw total: up to 10.0.5 the silk check also
    # collided with the pots' pot_drc rule areas (KiCad issue 24177, fixed in 10.0.6), which put the
    # total at 306 then and 69 on 10.0.8.
    assert kicadcli.involving(first, silk, pots_and_jacks) >= 40  # 59 on KiCad 10.0.8
    stamp(schwell, kit)
    report = drc(schwell)
    after = kicadcli.summarize(report)
    assert after.total < before.total / 2
    assert kicadcli.involving(report, silk, pots_and_jacks) == 0
    assert after.by_type["courtyards_overlap"] == 0
    assert kicadcli.validate_rules(KICAD_CLI_DEFAULT, schwell.pro) == "ok"


def test_a_header_overlapping_a_jack_is_reported(tmp_path, kit):
    board = copy_of(project_from_path(TEMPLATES_ROOT / "Full125Template"), tmp_path)
    # fx-Schwell rev 0.3's box header, 2.1 x 2.4 mm into the body of the input jack (kicad-v2mnf).
    add_footprints(board.pcb, footprint_block("Connector_PinHeader_1.27mm:PinHeader_2x07_P1.27mm_Vertical", "J7",
                                              84.25, 67.48, courtyard=(-2.4, -4.33, 3.65, 11.95)))
    collision = frozenset({"J102", "J7"})
    assert collision in overlaps(drc(board))                        # KiCad's own view, without the rules
    stamp(board, kit)
    assert collision in overlaps(drc(board))


@pytest.mark.parametrize("name", ["Full125Template", "Full125TemplateCapMult", "FullBoardChargePumpCapMult"])
def test_the_nested_jacks_of_the_125b_templates_stay_quiet(name, tmp_path, kit):
    board = copy_of(project_from_path(TEMPLATES_ROOT / name), tmp_path)
    nested = frozenset({"J102", "J104"})
    assert nested in overlaps(drc(board))                           # without the rules, KiCad does object
    stamp(board, kit)
    assert nested not in overlaps(drc(board))


def test_only_jack_footprints_are_in_class_jack(tmp_path, kit):
    board = write_project(tmp_path / "fx-Test", "fx-Test")
    add_footprints(board.pcb, *(footprint_block(fpid, ref, 20 * i, 100)
                                for i, (ref, fpid) in enumerate({**JACKS, **OTHER_CONNECTORS}.items())))
    stamp(board, kit)
    board.rules.write_text(board.rules.read_text() + (
        '(rule "probe jacks" (condition "A.hasComponentClass(\'Jack\') && A.Type == \'Footprint\'")'
        ' (constraint assertion "A.Type != \'Footprint\'"))\n'))
    found = {item["description"].removeprefix("Footprint ") for violation in drc(board)["violations"]
             if violation["type"] == "assertion_failure" for item in violation["items"]}
    assert found == set(JACKS)


def test_component_classes_from_project_file_are_honoured(schwell, kit):
    stamp(schwell, kit)
    probe = ('(rule "probe pots" (condition "A.hasComponentClass(\'Pot\') && A.Type == \'Footprint\'")'
             ' (constraint assertion "A.Type != \'Footprint\'"))\n')
    schwell.rules.write_text(schwell.rules.read_text() + probe)
    report = drc(schwell)
    pots = sum(1 for v in report["violations"] if v["type"] == "assertion_failure" and "probe pots" in v["description"])
    assert pots == 5                                              # RV1-RV5 on fx-Schwell


def test_broken_rules_file_is_detected(schwell):
    schwell.rules.write_text("(version 1)\n(rule \"bad\" (condition \"A.NoSuchProperty == 1\") (constraint clearance (min 0.2mm)))\n")
    assert kicadcli.validate_rules(KICAD_CLI_DEFAULT, schwell.pro) == "broken"
