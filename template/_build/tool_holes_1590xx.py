"""Put the drilled tool hole beside every pot hole of a 1590XX faceplate (KiCad python, pcbnew).

usage: tool_holes_1590xx.py FACEPLATE.kicad_pcb ...      (rewrites each in place; refuses one open in KiCad)

Every hole in a faceplate is a routed Edge.Cuts circle, so both Excellon files come out empty, and JLC's audit
rejected face-Revolver and face-IVP for a missing drill layer (2026-12-12, bead kicad-nx29d). One
faceplate.TOOL_HOLE_D NPTH per pot hole, at faceplate.tool_hole() under the knob and its nut, gives the NPTH file
real hits. The template's .kicad_dru rule "faceplate: tool hole web to a routed edge" holds DRC to
faceplate.TOOL_HOLE_WEB; KiCad checks no hole-to-Edge.Cuts distance without it. The builder (face_1590xx.py) calls
set_tool_holes for a new faceplate; this script does an existing one or the template. It replaces any tool holes
already there, refills the copper and saves the board, leaving the .kicad_pro as it was.
"""
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import faceplate as F  # noqa: E402
from fix_face1590xx import NM, is_circle, v  # noqa: E402


def pot_holes(board) -> list:
    """Face (x, y) of every faceplate.HOLE_R circle on Edge.Cuts, to the nm (hand-placed holes sit off the 0.1 um
    grid, and a rounded centre leaves the tool hole a hair inside the DRC web), row by row."""
    centres = [d.GetCenter() for d in board.GetDrawings() if is_circle(d, pcbnew.Edge_Cuts, F.HOLE_R)]
    return sorted(((c.x / NM, c.y / NM) for c in centres), key=lambda p: (p[1], p[0]))


def set_tool_holes(board, holes) -> None:
    """Replace the board's tool holes with one beside each pot hole, numbered H1... row by row."""
    for fp in list(board.GetFootprints()):
        if str(fp.GetFPID().GetLibItemName()) == F.TOOL_HOLE_FP:
            board.Delete(fp)
    size = pcbnew.VECTOR2I(int(round(F.TOOL_HOLE_D * NM)), int(round(F.TOOL_HOLE_D * NM)))
    for n, hole in enumerate(sorted(holes, key=lambda p: (p[1], p[0])), 1):
        fp = pcbnew.FOOTPRINT(board)
        fp.SetFPID(pcbnew.LIB_ID("", F.TOOL_HOLE_FP))     # no library nickname, so DRC's library check skips it
        fp.SetReference(f"H{n}")
        fp.Value().SetText("ToolHole")
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
        fp.SetAttributes(pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        pad = pcbnew.PAD(fp)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        pad.SetShape(pcbnew.PADSTACK.ALL_LAYERS, pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.PADSTACK.ALL_LAYERS, size)
        pad.SetDrillSize(size)
        pad.SetLayerSet(pad.UnplatedHoleMask())
        pad.SetNumber("")
        fp.Add(pad)
        fp.SetPosition(v(*F.tool_hole(hole)))
        board.Add(fp)


def main() -> None:
    paths = [Path(p) for p in sys.argv[1:]]
    if not paths:
        sys.exit(__doc__)
    for pcb in paths:
        if any((pcb.parent / f"~{pcb.stem}{ext}.lck").exists() for ext in (".kicad_pcb", ".kicad_pro")):
            sys.exit(f"{pcb} is open in KiCad (lock file present); close it first")
    for pcb in paths:
        board = pcbnew.LoadBoard(str(pcb))
        holes = pot_holes(board)
        if not holes:
            sys.exit(f"{pcb}: no r {F.HOLE_R} pot holes on Edge.Cuts")
        set_tool_holes(board, holes)
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        pro = pcb.with_suffix(".kicad_pro")
        keep = pro.read_bytes() if pro.exists() else None
        board.Save(str(pcb))
        if keep is not None:        # Save rewrites the project from pcbnew's defaults, dropping the fleet's settings
            pro.write_bytes(keep)
        print(f"{pcb}: {len(holes)} tool holes")


if __name__ == "__main__":
    main()
