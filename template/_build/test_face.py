"""Tests for the 1590XX faceplate: geometry (pure), the template fix and the faceplate builder (stdlib + pytest)."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import faceplate  # noqa: E402


def test_mirror_direction():
    assert faceplate.face_x(202.5) == pytest.approx(95.5)
    assert faceplate.board_to_tayda(202.5, 62.75) == pytest.approx((-38.0, -55.0))


def test_template_holes():
    assert faceplate.TEMPLATE_HOLES == [(x, y) for y in (62.75, 88.05) for x in (95.5, 117.5, 139.5, 161.5, 183.5, 205.5)]


def test_led_face():
    assert faceplate.LED_FACE == [(112.5, 128.15), (150.5, 128.15), (188.5, 128.15)]


def test_pharmacist_frame_steps():
    rects = faceplate.frame_rects([(62.75, [95.5, 117.5, 139.5, 161.5]), (88.05, [117.5, 139.5, 161.5])])
    assert rects[0] == pytest.approx((85.5, 54.0, 171.5, 77.15))       # step y = (75.0 + 88.05 - 8.75) / 2
    assert rects[1] == pytest.approx((107.5, 77.15, 171.5, 104.3))      # 88.05 + 12.25 + 4.0
    pts = faceplate.stepped_outline(rects)
    assert len(pts) == 6                                                # one step on the left


def test_frame_snaps_to_grid():
    # the Mocker's real shafts: TONE sits 0.25 mm west of BIAS, which must not make a 0.25 mm step in the frame
    pts = faceplate.frame_for([(183.5, 62.99), (205.41, 62.83), (183.25, 88.15)])
    assert pts == [(173.5, 54.0), (215.5, 54.0), (215.5, 77.15), (193.5, 77.15), (193.5, 104.3), (173.5, 104.3)]


def test_fillet_refuses_short_edges():
    with pytest.raises(ValueError):
        faceplate.fillet([(0, 0), (10, 0), (10, 5), (10.25, 5), (10.25, 10), (0, 10)], 2.0)

def test_fillet_closes():
    items = faceplate.fillet([(0, 0), (10, 0), (10, 10), (0, 10)], 2.0)
    assert sum(1 for i in items if i[0] == 'arc') == 4


def test_tayda_lines():
    lines = faceplate.tayda_lines([(202.5, 62.75)], [-38.0, 38.0], [-38.0, 0.0, 38.0])
    assert lines[0] == 'A\t8.2\t-38.0\t-55.0'                          # Tayda's own format keeps one decimal
    assert 'A\t12.4\t45.0\t0.0' not in lines and 'A\t5.2\t27.4\t0.0' in lines
    assert 'A\t12.4\t45.0\t38.0' in lines and 'A\t5.2\t27.4\t38.0' in lines
    assert lines[-1].startswith('C\t0\t')                               # side C copied last


# --- Task 2: the faceplate template ------------------------------------------------------------------------------
import subprocess  # noqa: E402

TEMPLATE = HERE.parent / "1950XXFacePlate" / "1950XXFacePlate.kicad_pcb"
REPO = HERE.parent.parent


def _template_messages():
    from check_face1590xx import check_face
    return check_face(TEMPLATE.read_text(), faceplate.TEMPLATE_HOLES, faceplate.LED_FACE)


def test_template_holes_exact():
    assert [m for m in _template_messages() if "hole" in m] == []


def test_template_trefoils():
    assert [m for m in _template_messages() if "trefoil" in m] == []


def test_template_no_125b():
    msgs = _template_messages()
    assert [m for m in msgs if "125B" in m or "User.4" in m] == []


def test_template_fill_current():
    assert [m for m in _template_messages() if "fill" in m] == []


def test_check_face_flags_old_template():
    from check_face1590xx import check_face
    old = subprocess.run(["git", "show", "ee40ad0:template/1950XXFacePlate/1950XXFacePlate.kicad_pcb"],
                         cwd=REPO, capture_output=True, text=True, check=True).stdout
    msgs = " | ".join(check_face(old, faceplate.TEMPLATE_HOLES, faceplate.LED_FACE))
    for word in ("hole", "trefoil", "125B", "fill"):
        assert word in msgs


# --- Task 3: the faceplate builder, run on fx-Revolver's V1 board -----------------------------------------------
import atexit  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

KICAD_PYTHON = "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3"
REVOLVER_REPO, REVOLVER_V1 = Path.home() / "Documents/repos/fx-Revolver", "a58b729"


def _revolver_v1() -> Path:
    """fx-Revolver's V1 board, read from its history: ten pots and three footswitch parts. V2 swapped two of the pots for
    toggles, which the builder refuses. A path that doesn't exist (the tests then skip) without that repository."""
    out = Path(tempfile.mkdtemp(prefix="revolver-v1-")) / "fx-Revolver.kicad_pcb"
    atexit.register(shutil.rmtree, out.parent, ignore_errors=True)
    git = subprocess.run(["git", "-C", str(REVOLVER_REPO), "show", f"{REVOLVER_V1}:fx-Revolver.kicad_pcb"],
                         capture_output=True)
    if git.returncode == 0:
        out.write_bytes(git.stdout)
    return out


REVOLVER = _revolver_v1()
PHARMACIST = "RV301,RV302,RV303,RV304,RV305,RV306,RV307"
MOCKER = "RV201,RV202,RV203"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not REVOLVER.exists():
        pytest.skip("fx-Revolver board not on this machine")
    out = tmp_path_factory.mktemp("face") / "face-Revolver"
    report = out.parent / "report.json"
    run = subprocess.run([KICAD_PYTHON, str(HERE / "face_1590xx.py"), str(REVOLVER), str(out), "face-Revolver",
                          "--title", "REVOLVER", "--supply", "9-18 VDC", "--frame", PHARMACIST, "--frame", MOCKER,
                          "--report", str(report)], capture_output=True, text=True)
    text = (out / "face-Revolver.kicad_pcb").read_text() if (out / "face-Revolver.kicad_pcb").exists() else ""
    rep = json.loads(report.read_text()) if report.exists() else {}
    return {"out": out, "run": run, "text": text, "report": rep}


def test_face_holes_follow_pots(built):
    from check_face1590xx import board_pots, check_face
    pots = board_pots(REVOLVER.read_text())
    assert len(pots) == 10
    holes = [(faceplate.face_x(sx), sy) for _ref, _ctl, sx, sy in pots]
    msgs = check_face(built["text"], holes, faceplate.LED_FACE)
    assert [m for m in msgs if "hole" in m] == [], built["run"].stderr[-2000:]


def test_face_labels_clear(built):
    from check_face1590xx import board_pots, check_face
    pots = board_pots(REVOLVER.read_text())
    rep = built["report"]
    assert sorted(lab[0].replace("\n", " ") for lab in rep["labels"]) == sorted(ctl for _r, ctl, _x, _y in pots)
    holes = [(faceplate.face_x(sx), sy) for _ref, _ctl, sx, sy in pots]
    msgs = check_face(built["text"], holes, faceplate.LED_FACE, labels=rep["labels"], frames=rep["frames"])
    assert msgs == []
    assert len(rep["frames"]) == 2


def test_face_text(built):
    text = built["text"]
    for s in ('"REVOLVER"', '"9-18 VDC"', '"z2a 2026"'):
        assert s in text
    assert '(gr_text "CONTROL"' not in text and '"PEDALNAME"' not in text


def test_face_tayda(built):
    lines = (built["out"] / "face-Revolver-tayda-drill.txt").read_text().splitlines()
    assert sum(1 for line in lines if line.startswith("A\t8.2\t")) == 10
    assert sum(1 for line in lines if line.startswith("A\t12.4\t")) == 3
    assert sum(1 for line in lines if line.startswith("A\t5.2\t")) == 3
    assert "A\t8.2\t-37.92\t54.91" in lines                            # RV201, shaft (92.59, 62.83)



# --- Final-review fix pass: two-line fallback, overwrite guard, hardware read from the board ------------------------
from check_full1590xx import _items  # noqa: E402


def _build(board: Path, out: Path, *extra):
    return subprocess.run([KICAD_PYTHON, str(HERE / "face_1590xx.py"), str(board), str(out), out.name,
                           "--title", "T", "--frame", PHARMACIST, "--frame", MOCKER, *extra],
                          capture_output=True, text=True)


def _variant(tmp_path: Path, edit) -> Path:
    """A copy of the fx-Revolver board with one footprint block edited (edit(ref, block) -> new block or None)."""
    if not REVOLVER.exists():
        pytest.skip("fx-Revolver board not on this machine")
    text = REVOLVER.read_text()
    for item in _items(text):
        if item.startswith("(footprint"):
            ref = item.split('(property "Reference" "', 1)[1].split('"', 1)[0]
            new = edit(ref, item)
            if new is not None and new != item:
                text = text.replace(item, new)
            elif new is None:
                text = text.replace("\n\t" + item, "")
    board = tmp_path / "variant.kicad_pcb"
    board.write_text(text)
    return board


def test_face_two_line_fallback(built):
    text = built["text"]
    i = text.index('(gr_text "BOOST\\nGAIN"')
    block = text[i:text.index("(render_cache", i)]
    assert "(size 2.5 2.25)" in block and "justify bottom" not in block      # full size, centred (Andy's edit)


def test_builder_refuses_existing(built):
    before = (built["out"] / "face-Revolver.kicad_pcb").read_text()
    run = _build(REVOLVER, built["out"])
    assert run.returncode != 0 and "exists" in run.stdout + run.stderr
    assert (built["out"] / "face-Revolver.kicad_pcb").read_text() == before


def test_builder_refuses_locked(tmp_path):
    if not REVOLVER.exists():
        pytest.skip("fx-Revolver board not on this machine")
    out = tmp_path / "face-X"
    out.mkdir()
    (out / "~face-X.kicad_pcb.lck").write_text("{}")
    run = _build(REVOLVER, out, "--force")
    assert run.returncode != 0 and "open in KiCad" in run.stdout + run.stderr
    assert not (out / "face-X.kicad_pcb").exists()


def test_builder_two_switch(tmp_path):
    board = _variant(tmp_path, lambda ref, b: None if ref in ("D110", "J106", "J108") else b)
    # drops the centre LED + switch: J106 was the plain header, J108 is the footswitch part
    out = tmp_path / "face-Two"
    run = _build(board, out)
    assert run.returncode == 0, run.stdout + run.stderr
    lines = (out / "face-Two-tayda-drill.txt").read_text().splitlines()
    assert [ln for ln in lines if ln.startswith(("A\t12.4", "A\t5.2"))] == [
        "A\t12.4\t45.0\t-38.0", "A\t12.4\t45.0\t38.0", "A\t5.2\t27.4\t-38.0", "A\t5.2\t27.4\t38.0"]
    from check_face1590xx import check_face
    msgs = check_face((out / "face-Two.kicad_pcb").read_text(), [], [(112.5, 128.15), (188.5, 128.15)])
    assert [m for m in msgs if "trefoil" in m] == []


def test_builder_row3_label_over_led(tmp_path):
    # a row-3 pot builds, but its label under the knob would print across the footswitch LED below it
    board = _variant(tmp_path, lambda ref, b: b.replace("(at 114.75 104.145106)", "(at 114.75 129.75)")
                     if ref == "RV202" else b)
    run = _build(board, tmp_path / "face-Row3")
    out = run.stdout + run.stderr
    assert run.returncode != 0 and "LED window" in out and "--no-label RV202" in out
    assert not (tmp_path / "face-Row3" / "face-Row3-tayda-drill.txt").exists()


def test_builder_rejects_off_row_pot(tmp_path):
    board = _variant(tmp_path, lambda ref, b: b.replace("(at 114.75 104.145106)", "(at 114.75 136)")
                     if ref == "RV202" else b)
    run = _build(board, tmp_path / "face-OffRow")
    assert run.returncode != 0 and "row 1, 2 or 3" in run.stdout + run.stderr


def test_builder_rejects_unknown_panel_part(tmp_path):
    board = _variant(tmp_path, lambda ref, b: b.replace("16MM_B.MOUNT", "16MM_DUALGANG", 1) if ref == "RV202" else b)
    run = _build(board, tmp_path / "face-Unknown")
    assert run.returncode != 0 and "unsupported" in (run.stdout + run.stderr).lower()


# --- Row 3, quarter-turned pots and a bi-colour LED: fx-IVP (bead kicad-fhtw) --------------------------------------
IVP = Path.home() / "Documents/repos/fx-IVP/fx-IVP.kicad_pcb"
IVP_ARGS = ["--title", "IVP PREAMP", "--supply", "9-18 VDC",
            "--label", "RV4=HIGH", "--label", "RV5=HI-MID", "--label", "RV6=LO-MID", "--label", "RV7=LOW",
            "--no-label", "RV8,RV9,RV10,RV11", "--row-name", "2=LEVEL", "--row-name", "3=FREQ",
            "--led-label", "1:left=ON", "--led-label", "2:above=PEAK", "--led-label", "3:right=CHANNEL"]


@pytest.fixture(scope="module")
def ivp(tmp_path_factory):
    if not IVP.exists():
        pytest.skip("fx-IVP board not on this machine")
    out = tmp_path_factory.mktemp("ivp") / "face-IVP"
    report = out.parent / "report.json"
    run = subprocess.run([KICAD_PYTHON, str(HERE / "face_1590xx.py"), str(IVP), str(out), "face-IVP", *IVP_ARGS,
                          "--report", str(report)], capture_output=True, text=True)
    text = (out / "face-IVP.kicad_pcb").read_text() if (out / "face-IVP.kicad_pcb").exists() else ""
    rep = json.loads(report.read_text()) if report.exists() else {}
    return {"out": out, "run": run, "text": text, "report": rep}


def test_rotated_pot_shafts():
    if not IVP.exists():
        pytest.skip("fx-IVP board not on this machine")
    from check_face1590xx import board_pots
    pots = {r: (x, y) for r, _c, x, y in board_pots(IVP.read_text())}
    assert len(pots) == 14
    assert pots["RV8"] == pytest.approx((180.5, 113.75), abs=0.01)      # anchor (196.5, 113.75), rot 90
    assert pots["RV11"] == pytest.approx((114.5, 113.75), abs=0.05)     # anchor (98.5, 113.78), rot -90
    assert pots["RV10"] == pytest.approx((136.5, 113.75), abs=0.01)     # rot 0, 16 mm north


def test_bicolour_led_centre():
    if not IVP.exists():
        pytest.skip("fx-IVP board not on this machine")
    from check_face1590xx import board_leds
    leds = {r: (x, y) for r, x, y in board_leds(IVP.read_text())}
    assert leds["D201"] == pytest.approx((109.5, 128.15), abs=0.01)     # LED_D5.0mm-3: the middle pad
    assert sorted(round(x, 2) for x, _y in leds.values()) == [109.5, 147.5, 185.5]


def test_ivp_face_builds(ivp):
    run = ivp["run"]
    assert run.returncode == 0, run.stdout + run.stderr[-2000:]
    assert "PASS" in run.stdout


def test_project_names_its_own_schematic(ivp):
    """board.Save writes the project file again, and it carried the template's top-level sheet name with it."""
    pro = json.loads((ivp["out"] / "face-IVP.kicad_pro").read_text())
    sheets = pro["schematic"]["top_level_sheets"]
    assert [(s["filename"], s["name"]) for s in sheets] == [("face-IVP.kicad_sch", "face-IVP")]


def test_ivp_face_labels(ivp):
    rep = ivp["report"]
    assert sorted(lab[0] for lab in rep["labels"]) == sorted(
        ["MASTER", "PREGAIN", "BASS", "TREBLE", "TUBE", "CLEAN", "HIGH", "HI-MID", "LO-MID", "LOW"])
    assert [n[0] for n in rep["names"]] == ["LEVEL", "FREQ", "ON", "PEAK", "CHANNEL"]
    assert all(lab[4] < 103.0 for lab in rep["labels"])                 # nothing under the row-3 knobs
    names = {n[0]: n for n in rep["names"]}
    assert (names["LEVEL"][1] + names["LEVEL"][3]) / 2 == pytest.approx(99.0, abs=0.15)  # glyph side bearings
    assert (names["FREQ"][2] + names["FREQ"][4]) / 2 == pytest.approx(113.75, abs=0.3)
    text = ivp["text"]
    for s in ('"IVP PREAMP"', '"9-18 VDC"', '(gr_text "LEVEL"', '(gr_text "FREQ"'):
        assert s in text
    i = text.index('(gr_text "LEVEL"')
    assert '(layer "F.Mask")' in text[i:i + 200]


def test_ivp_led_labels(ivp):
    names = {n[0]: n[1:] for n in ivp["report"]["names"]}
    on, peak, ch = names["ON"], names["PEAK"], names["CHANNEL"]
    assert on[2] == pytest.approx(112.5 - 3.5 - 0.8, abs=0.01)          # ink right edge, left of the bypass LED
    assert ch[0] == pytest.approx(188.5 + 3.5 + 0.8, abs=0.01)          # ink left edge, right of the channel LED
    assert (peak[0] + peak[2]) / 2 == pytest.approx(150.5, abs=0.01)    # centred over the PEAK LED
    assert peak[3] == pytest.approx(128.15 - 3.5 - 0.8, abs=0.01)       # ink bottom above its window
    for x0, y0, x1, y1 in (on, ch):
        assert (y0 + y1) / 2 == pytest.approx(128.15, abs=0.01)
    import math
    for kx in (139.5, 161.5):                                           # PEAK clears both 21 mm knobs
        gap = math.hypot(max(peak[0] - kx, 0, kx - peak[2]), max(peak[1] - 113.75, 0, 113.75 - peak[3])) - 10.5
        assert gap >= 0.25


def test_builder_rejects_led_label_under_knob(tmp_path):
    if not IVP.exists():
        pytest.skip("fx-IVP board not on this machine")
    for bad, why in (("1:above=ON", "runs under the knob"), ("2:below=PEAK", "SIDE left, right or above")):
        args = [a if a != "1:left=ON" else bad for a in IVP_ARGS]
        run = subprocess.run([KICAD_PYTHON, str(HERE / "face_1590xx.py"), str(IVP), str(tmp_path / "face-Bad"),
                              "face-Bad", *args], capture_output=True, text=True)
        assert run.returncode != 0 and why in run.stdout + run.stderr


def test_ivp_face_holes_and_leds(ivp):
    from check_face1590xx import check_face
    rep = ivp["report"]
    assert len(rep["holes"]) == 14
    assert sum(1 for _x, y in rep["holes"] if abs(y - faceplate.ROW3) < 0.05) == 4
    msgs = check_face(ivp["text"], [tuple(h) for h in rep["holes"]], faceplate.LED_FACE,
                      labels=rep["labels"], names=rep["names"])
    assert msgs == []


def test_ivp_face_tayda(ivp):
    lines = (ivp["out"] / "face-IVP-tayda-drill.txt").read_text().splitlines()
    assert sum(1 for line in lines if line.startswith("A\t8.2\t")) == 14
    assert "A\t8.2\t13.0\t-33.0" in lines                              # RV8, row 3, quarter-turned
    assert [ln for ln in lines if ln.startswith(("A\t12.4", "A\t5.2"))] == [
        "A\t12.4\t45.0\t-38.0", "A\t12.4\t45.0\t38.0",                 # two switches: no centre one under PEAK
        "A\t5.2\t27.4\t-38.0", "A\t5.2\t27.4\t0.0", "A\t5.2\t27.4\t38.0"]


def test_builder_rejects_bad_row_name(tmp_path):
    if not IVP.exists():
        pytest.skip("fx-IVP board not on this machine")
    for bad, why in (("0=LEVEL", "ROW 1, 2 or 3"), ("2=LEVEL CONTROLS", "runs under the knob")):
        args = [a if a != "2=LEVEL" else bad for a in IVP_ARGS]
        run = subprocess.run([KICAD_PYTHON, str(HERE / "face_1590xx.py"), str(IVP), str(tmp_path / "face-Bad"),
                              "face-Bad", *args], capture_output=True, text=True)
        assert run.returncode != 0 and why in run.stdout + run.stderr


def _switch_part(kind, x, y):
    return (f'\t(footprint "Backpack_Pedal:Footswitch_{kind}_v1"\n\t\t(layer "F.Cu")\n\t\t(at {x} {y})\n'
            f'\t\t(property "Reference" "J1"\n\t\t\t(at 0 0 0)\n\t\t)\n\t)\n')


def test_footswitches_from_the_footswitch_parts():
    from check_face1590xx import board_footswitches
    board = ("(kicad_pcb\n" + _switch_part("Smallfoot", 185.5, 145.75) + _switch_part("Bigfoot", 109.5, 145.75)
             + _switch_part("Smallfoot", 147.5, 120.0) + ")\n")             # the last one is on no switch hole
    assert board_footswitches(board) == [-38.0, 38.0]


def test_footswitches_from_headers():
    from check_face1590xx import board_footswitches
    if REVOLVER.exists():
        assert board_footswitches(REVOLVER.read_text()) == [-38.0, 0.0, 38.0]
    if IVP.exists():
        assert board_footswitches(IVP.read_text()) == [-38.0, 38.0]


# --- Tool holes: JLC's audit rejected routed-only faceplates for an empty drill file (2026-12-12, kicad-nx29d) ----
import re  # noqa: E402

KICAD_CLI = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"


def _tool_fps(text):
    return [i for i in _items(text) if i.startswith('(footprint "%s"' % faceplate.TOOL_HOLE_FP)]


def test_tool_hole_beside_pot_hole():
    assert faceplate.tool_hole((95.5, 62.75)) == pytest.approx((95.5, 58.0))    # 4.0 hole + 0.5 web + 0.25 radius


def test_template_tool_holes():
    assert len(_tool_fps(TEMPLATE.read_text())) == 12
    assert [m for m in _template_messages() if "tool hole" in m] == []


def test_check_face_wants_tool_holes():
    from check_face1590xx import check_face
    text = TEMPLATE.read_text()
    msgs = check_face(text.replace("\n\t" + _tool_fps(text)[0], ""), faceplate.TEMPLATE_HOLES, faceplate.LED_FACE)
    assert len([m for m in msgs if m.startswith("tool hole missing")]) == 1


def test_face_npth_drill_file(built, tmp_path):
    """The point of it all: the NPTH Excellon file JLC reads has one hit per pot hole."""
    run = subprocess.run([KICAD_CLI, "pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th",
                          "--output", str(tmp_path) + "/", str(built["out"] / "face-Revolver.kicad_pcb")],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    npth = next(tmp_path.glob("*-NPTH.drl")).read_text().splitlines()
    assert [ln for ln in npth if ln.startswith("T1C")] == ["T1C0.500"]
    assert len([ln for ln in npth if ln.startswith("X")]) == 10


def _hole_violations(pcb: Path, tmp: Path) -> list:
    rpt = tmp / (pcb.stem + "-drc.rpt")
    subprocess.run([KICAD_CLI, "pcb", "drc", "--severity-error", "--output", str(rpt), str(pcb)],
                   capture_output=True, text=True)
    return [ln for ln in rpt.read_text().splitlines() if ln.startswith("[hole_clearance]")]


def test_dru_holds_the_web(built, tmp_path):
    """KiCad measures no hole-to-Edge.Cuts distance without the template's rule; 0.1 mm closer must fail DRC."""
    assert _hole_violations(built["out"] / "face-Revolver.kicad_pcb", tmp_path) == []
    copy = tmp_path / "face-Revolver"
    shutil.copytree(built["out"], copy)
    pcb = copy / "face-Revolver.kicad_pcb"
    text = pcb.read_text()
    fp = _tool_fps(text)[0]
    x, y = re.search(r"\(at (-?[\d.]+) (-?[\d.]+)\)", fp).groups()
    pcb.write_text(text.replace(fp, fp.replace(f"(at {x} {y})", f"(at {x} {float(y) + 0.1:.4f})", 1)))
    web = [h for h in _hole_violations(pcb, tmp_path) if "tool hole web" in h]      # unfilled copper trips too
    assert len(web) == 1 and "actual 0.4000 mm" in web[0]


TEMPLATE_125B = HERE.parent / "125BFacePlate" / "125BFacePlate.kicad_pcb"


def _uuid(item):
    return re.search(r'\(uuid "([^"]+)"\)', item).group(1)


def _pot_hole_groups(text):
    """(tool hole uuids, {pot hole circle uuid: centre}, member sets of the "pot hole" groups)."""
    from check_face1590xx import _circle
    items = _items(text)
    tools = {_uuid(i) for i in _tool_fps(text)}
    circles = {_uuid(i): _circle(i)[:2] for i in items
               if i.startswith("(gr_circle") and '(layer "Edge.Cuts")' in i and abs(_circle(i)[2] - faceplate.HOLE_R) < 0.05}
    groups = [set(re.findall(r'"([0-9a-f-]{36})"', i.split("(members", 1)[1])) for i in items
              if i.startswith('(group "pot hole"')]
    return tools, circles, groups


@pytest.mark.parametrize("pcb, n", [(TEMPLATE, 12), (TEMPLATE_125B, 6)])
def test_template_tool_holes_grouped(pcb, n):
    """Each tool hole shares a "pot hole" group with its circle, so deleting an unused hole in KiCad takes it along."""
    from check_face1590xx import _check_tool_holes
    text = pcb.read_text()
    tools, circles, groups = _pot_hole_groups(text)
    assert len(tools) == len(circles) == len(groups) == n
    assert all(len(g) == 2 and len(g & tools) == 1 and len(g & set(circles)) == 1 for g in groups)
    assert _check_tool_holes(_items(text), list(circles.values())) == []
    assert '(rule "faceplate: tool hole web to a routed edge"' in pcb.with_suffix(".kicad_dru").read_text()


def test_face_tool_holes_grouped(built):
    tools, circles, groups = _pot_hole_groups(built["text"])
    assert len(tools) == len(circles) == len(groups) == 10
    assert all(len(g) == 2 and len(g & tools) == 1 for g in groups)
