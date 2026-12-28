"""Full125Template's mechanics: backpack and Smallfoot positions, the trace lane under the footswitch pins, the outline.

Runs under KiCad's python (needs pcbnew)."""
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
PCB = Path(__file__).resolve().parent.parent / "Full125Template" / "fx-Full125B.kicad_pcb"
CENTRE_X, SWITCH_Y = 110.0, 145.75       # the enclosure's X centreline and footswitch hole


def mm(v):
    return round(v / 1e6, 3)


@pytest.fixture(scope="module")
def board():
    return pcbnew.LoadBoard(str(PCB))


def pads(board, ref):
    return {p.GetNumber(): p for p in board.FindFootprintByReference(ref).Pads()}


def guides(board):
    return [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.User_3 and d.IsLocked()]


def test_backpack_is_the_only_power_section(board):
    refs = {f.GetReference() for f in board.GetFootprints()}
    assert "BP101" in refs
    assert not refs & {"D101", "R101", "L101", "C101", "N101"}
    assert {z.GetNetname() for z in board.Zones()} == {"GND", "JACK_IN", "JACK_OUT"}


def test_backpack_headers_straddle_the_centreline(board):
    p = pads(board, "BP101")
    assert (mm(p["P1"].GetPosition().x), mm(p["P1"].GetPosition().y)) == (113.6, 58.5)
    # 0.1 mm off centre: dead centre puts the keepout over J102's courtyard
    assert (mm(p["P1"].GetPosition().x) + mm(p["A4"].GetPosition().x)) / 2 == pytest.approx(CENTRE_X + 0.1)


def test_guides_mark_the_placed_headers(board):
    circles = {(mm(d.GetCenter().x), mm(d.GetCenter().y)) for d in guides(board)
               if d.GetClass() == "PCB_SHAPE" and d.GetShape() == pcbnew.SHAPE_T_CIRCLE}
    p = pads(board, "BP101")
    for n in ("P1", "A4", ""):                   # "" is the hold-down pin
        assert (mm(p[n].GetPosition().x), mm(p[n].GetPosition().y)) in circles, n


def test_smallfoot_sits_on_its_hole(board):
    at = board.FindFootprintByReference("J101").GetPosition()
    assert mm(at.x) == CENTRE_X
    assert abs(mm(at.y) - SWITCH_Y) <= 0.2       # the bushing's play in the hole


def test_half_mm_trace_fits_under_the_smallfoot_pins(board):
    edge = board.GetDesignSettings().m_CopperEdgeClearance
    clear = board.GetDesignSettings().m_NetSettings.GetDefaultNetclass().GetClearance()
    bottom = max(p.GetPosition().y + p.GetSize().y // 2 for p in pads(board, "J101").values())
    lane = [d for d in guides(board) if d.GetClass() == "PCB_SHAPE" and d.GetShape() == pcbnew.SHAPE_T_RECT]
    assert len(lane) == 1
    top, low = sorted((lane[0].GetStart().y, lane[0].GetEnd().y))
    assert mm(low - top) == 0.5
    assert top - bottom >= clear
    assert pcbnew.FromMM(135.1) - low >= edge


def test_no_bottom_ears(board):
    pts = [q for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts for q in (d.GetStart(), d.GetEnd())]
    assert mm(max(q.y for q in pts)) == 135.1
    assert mm(min(q.y for q in pts)) == 43.0
    ends = sorted((q.x, q.y) for q in pts)       # a closed outline uses every end point exactly twice
    assert ends[::2] == ends[1::2]
