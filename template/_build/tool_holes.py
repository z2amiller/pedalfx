"""Put a drilled tool hole beside every pot hole of a faceplate, 125B or 1590XX (KiCad python, pcbnew).

usage: tool_holes.py FACEPLATE.kicad_pcb ...      (rewrites each in place; refuses one open in KiCad)

Every hole in a faceplate is a routed Edge.Cuts circle, so both Excellon files come out empty, and JLC's audit
rejected face-Revolver and face-IVP for a missing drill layer (2026-12-12, bead kicad-nx29d). One
faceplate.TOOL_HOLE_D NPTH per pot hole (a faceplate.HOLE_R circle), at faceplate.tool_hole() under the knob and its
nut, gives the NPTH file real hits.
- Each tool hole is grouped with its pot hole ("pot hole"), so deleting or moving an unused hole in KiCad takes
  its tool hole along instead of leaving a bare 0.5 mm hole in the panel.
- The project's .kicad_dru gets RULE if it lacks it: KiCad measures no hole-to-Edge.Cuts distance without it.
- The 1590XX builder (face_1590xx.py) calls remove_tool_holes and add_tool_holes itself. This script does an
  existing faceplate or a template: it replaces any tool holes already there, refills the copper and saves the
  board, leaving the .kicad_pro as it was.
"""
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import faceplate as F  # noqa: E402
from fix_face1590xx import NM, is_circle, v  # noqa: E402

GROUP = "pot hole"
RULE_NAME = "faceplate: tool hole web to a routed edge"
RULE = f"""# Faceplates: the drilled tool hole beside each routed pot hole (pedalfx template/_build/tool_holes.py) keeps
# {F.TOOL_HOLE_WEB} mm of FR-4 to the routed edge. KiCad measures no hole-to-Edge.Cuts distance without this rule, and
# JLC gives no NPTH-to-routed-edge minimum, so it is JLC's 0.45 mm pad hole-to-hole spacing rounded up.
(rule "{RULE_NAME}"
  (condition "A.Pad_Type == 'NPTH, mechanical' && B.Layer == 'Edge.Cuts'")
  (constraint physical_hole_clearance (min {F.TOOL_HOLE_WEB}mm)))
"""


def pot_holes(board) -> list:
    """Face (x, y) of every faceplate.HOLE_R circle on Edge.Cuts, to the nm (hand-placed holes sit off the 0.1 um
    grid, and a rounded centre leaves the tool hole a hair inside the DRC web), row by row."""
    centres = [d.GetCenter() for d in board.GetDrawings() if is_circle(d, pcbnew.Edge_Cuts, F.HOLE_R)]
    return sorted(((c.x / NM, c.y / NM) for c in centres), key=lambda p: (p[1], p[0]))


def _is_tool_hole(item) -> bool:
    return item.GetClass() == "FOOTPRINT" and str(item.GetFPID().GetLibItemName()) == F.TOOL_HOLE_FP


def remove_tool_holes(board) -> None:
    """Delete every tool hole and dissolve its group, so the pot holes are free to be deleted or replaced."""
    for g in list(board.Groups()):
        if any(_is_tool_hole(i) for i in g.GetItems()):
            g.RemoveAll()
            board.Delete(g)
    for fp in list(board.GetFootprints()):
        if _is_tool_hole(fp):
            board.Delete(fp)


def add_tool_holes(board, holes) -> None:
    """One tool hole beside each pot hole, numbered H1... row by row and grouped with that hole's circle."""
    circles = {(d.GetCenter().x, d.GetCenter().y): d for d in board.GetDrawings()
               if is_circle(d, pcbnew.Edge_Cuts, F.HOLE_R) and d.GetParentGroup() is None}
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
        c = v(*hole)
        circle = circles.get((c.x, c.y))
        if circle is not None:
            g = pcbnew.PCB_GROUP(board)
            g.SetName(GROUP)
            board.Add(g)
            g.AddItem(circle)
            g.AddItem(fp)


def set_tool_holes(board, holes) -> None:
    remove_tool_holes(board)
    add_tool_holes(board, holes)


def ensure_rule(dru: Path) -> bool:
    """Append RULE to a project's .kicad_dru unless a rule of that name is there. Returns True if it wrote."""
    text = dru.read_text() if dru.exists() else "(version 1)\n"
    if f'(rule "{RULE_NAME}"' in text:
        return False
    dru.write_text(text + ("" if text.endswith("\n") else "\n") + RULE)
    return True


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
        rule = ensure_rule(pcb.with_suffix(".kicad_dru"))
        print(f"{pcb}: {len(holes)} tool holes" + ("; added the DRC rule" if rule else ""))


if __name__ == "__main__":
    main()
