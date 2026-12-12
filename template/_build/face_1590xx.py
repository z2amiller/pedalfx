"""Build a 1590XX faceplate project and its Tayda drill list from a main board (KiCad python, pcbnew).

usage: face_1590xx.py BOARD OUT_DIR NAME --title TEXT [--supply TEXT] [--frame REFS ...]
                      [--label REF=TEXT ...] [--no-label REFS ...] [--row-name ROW=TEXT ...]
                      [--led-label SPOT:SIDE=TEXT ...] [--report JSON] [--force]

Spec: ~/Claude/docs/superpowers/specs/2026-11-21-revolver-faceplate-design.md. Starts from the 1590XX faceplate
template (pedalfx/template/1950XXFacePlate) and, from the board's own parts:
- drills a hole (Edge.Cuts r 4.0) on every 16MM_B.MOUNT pot shaft (the drills follow the pots, Andy's 1590XX rule),
  rows 1-3, a quarter-turned pot included, and a 0.5 mm NPTH beside each under the knob, grouped with it
  (tool_holes.py), so the NPTH drill file is not empty;
- labels each pot with its Control field 12.25 mm below the hole, in the template's CONTROL text style. --label
  REF=TEXT replaces a pot's text and --no-label REFS drops its label: fx-IVP names each EQ band once, between its
  Level and Freq knobs, because a row-3 label under its knob prints across the footswitch LEDs. A label that
  would come within 0.75 mm of its frame, a hole or an LED window breaks onto two full-size lines centred on the
  label row (Andy's fallback); only if that still crowds does it narrow its characters, down to 1.8 mm;
- --row-name ROW=TEXT puts a row name (fx-IVP's LEVEL and FREQ) in exposed copper, 2 mm text, ROW_NAME_DX left of
  that row's leftmost knob;
- --led-label SPOT:SIDE=TEXT names a footswitch LED in the same 2 mm exposed-copper text, on its left, right or above
  it, LED_LABEL_GAP clear of its glow-through window. SPOT counts the template's LED spots from the player's left
  (1-3). fx-IVP: ON left of the bypass LED, PEAK above the centre one, CHANNEL right of the channel LED; the fleet's
  usual spot, 4.85 mm above every LED, is under fx-IVP's row-3 knobs;
- draws an exposed-copper (F.Mask) frame around each --frame group, stepped to the rows it occupies;
- keeps a glow-through LED trefoil only where the board has a through-hole LED, and writes an LED line for those
  spots and a footswitch line for each Tiny footswitch header the board carries;
- sets the title and supply text, refills the copper, saves, writes NAME-tayda-drill.txt and checks the result.
It refuses to overwrite an existing faceplate without --force, and always refuses one that is open in KiCad. It
stops on panel parts it does not know (toggles, other pot footprints) and on pots outside rows 1-3.
"""
import argparse
import json
import math
import shutil
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import faceplate as F  # noqa: E402
import geometry as G  # noqa: E402
from check_face1590xx import (HOLE_R, LABEL_CLEAR, LED_WINDOW_R, _box_circle_gap, _box_in_poly,  # noqa: E402
                              board_footswitches, board_leds, board_pots, board_unsupported, check_face)
from fix_face1590xx import NM, is_circle, mm, v  # noqa: E402
from tool_holes import add_tool_holes, remove_tool_holes  # noqa: E402

TEMPLATE_DIR, TEMPLATE = HERE.parent / "1950XXFacePlate", "1950XXFacePlate"
MIN_CHAR_W = 1.8            # Andy's call to make: 'BOOST GAIN' needs ~1.85 mm to fit 18.5 mm (2026-11-21 ruling)
KNOB_R = 10.5               # knobs up to 21 mm across, as check_face (fx-Electro) assumes
ANNOT_H, ANNOT_W = 2.0, 1.8  # gold (F.Mask) row names and LED labels; PEAK at this size clears 21 mm knobs by 0.45 mm
LED_LABEL_GAP = 0.8         # an LED label's ink to its glow-through window: LABEL_CLEAR plus rounding margin
KNOB_CLEAR = 0.25           # an LED label's ink to a 21 mm knob's edge
BORDER = (81.25, 45.75, 218.75, 134.25)   # inner edges of the template's exposed-copper border lines


def copy_project(out_dir: Path, name: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext in (".kicad_sch", ".kicad_dru"):
        shutil.copy(TEMPLATE_DIR / (TEMPLATE + ext), out_dir / (name + ext))
    pro = json.loads((TEMPLATE_DIR / (TEMPLATE + ".kicad_pro")).read_text())
    pro.setdefault("meta", {})["filename"] = name + ".kicad_pro"
    (out_dir / (name + ".kicad_pro")).write_text(json.dumps(pro, indent=2) + "\n")
    shutil.copy(TEMPLATE_DIR / ".gitignore", out_dir / ".gitignore")


def name_schematic(out_dir: Path, name: str) -> None:
    """board.Save rewrites the project file from the template's project, top-level sheet included; point that
    sheet at this face's own schematic (KiCad otherwise finds no 1950XXFacePlate.kicad_sch and renames it on open)."""
    path = out_dir / (name + ".kicad_pro")
    pro = json.loads(path.read_text())
    sheets = pro.setdefault("schematic", {}).setdefault("top_level_sheets", [])
    for s in sheets:
        if s.get("filename") == TEMPLATE + ".kicad_sch":
            s["filename"], s["name"] = name + ".kicad_sch", name
    path.write_text(json.dumps(pro, indent=2) + "\n")


def frame_poly(group):
    """The stepped outline around a group of pots, drawn on the template grid (faceplate.frame_for)."""
    return F.frame_for([(F.face_x(sx), sy) for _ref, _ctl, sx, sy in group])


def draw_frame(board, poly) -> None:
    for item in F.fillet(poly, F.FRAME_R):
        s = pcbnew.PCB_SHAPE(board)
        s.SetLayer(pcbnew.F_Mask)
        s.SetWidth(int(F.FRAME_W * NM))
        if item[0] == "line":
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(v(*item[1]))
            s.SetEnd(v(*item[2]))
        else:
            s.SetShape(pcbnew.SHAPE_T_ARC)
            s.SetArcGeometry(v(*item[1]), v(*item[2]), v(*item[3]))
        board.Add(s)


def set_holes(board, holes) -> None:
    old = [d for d in board.GetDrawings() if is_circle(d, pcbnew.Edge_Cuts, HOLE_R)]
    width = old[0].GetWidth()
    for d in old:
        board.Delete(d)
    for x, y in holes:
        c = pcbnew.PCB_SHAPE(board)
        c.SetShape(pcbnew.SHAPE_T_CIRCLE)
        c.SetLayer(pcbnew.Edge_Cuts)
        c.SetStart(v(x, y))
        c.SetEnd(v(x + HOLE_R, y))
        c.SetWidth(width)
        board.Add(c)


def box(t):
    b = t.GetBoundingBox()
    return (b.GetLeft() / NM, b.GetTop() / NM, b.GetRight() / NM, b.GetBottom() / NM)


def fits(t, poly, holes, windows=()) -> bool:
    b = box(t)
    return (poly is None or _box_in_poly(b, poly, LABEL_CLEAR)) and all(
        _box_circle_gap(b, h, HOLE_R) >= LABEL_CLEAR for h in holes) and all(
        _box_circle_gap(b, w, LED_WINDOW_R) >= LABEL_CLEAR for w in windows)


def _copy_text(board, proto):
    t = pcbnew.Cast_to_PCB_TEXT(proto.Duplicate())
    board.Add(t)
    return t


def place_labels(board, pots, poly_of, holes, windows):
    """Fill the CONTROL placeholders, nearest first (copying one when a board has more labels than the template's 12);
    return the labels whose characters had to be narrowed."""
    spare = [d for d in board.GetDrawings() if d.GetClass() == "PCB_TEXT" and d.GetText() == "CONTROL"]
    proto = spare[0]
    narrowed = []
    for ref, ctl, sx, sy in sorted(pots, key=lambda p: (p[3], F.face_x(p[2]))):
        at = (F.face_x(sx), sy + F.LABEL_DY)
        if spare:
            t = min(spare, key=lambda d: math.hypot(mm(d.GetPosition())[0] - at[0], mm(d.GetPosition())[1] - at[1]))
            spare.remove(t)
        else:
            t = _copy_text(board, proto)
        t.SetText(ctl)
        t.SetPosition(v(*at))
        full = t.GetTextWidth()
        if not fits(t, poly_of.get(ref), holes, windows) and " " in ctl:
            # Andy's fallback (face-Revolver, 2026-11-21): two full-size lines, centred on the label row
            t.SetText(ctl.replace(" ", "\n", 1))
            t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
            narrowed.append((ref, ctl, "two lines"))
        while not fits(t, poly_of.get(ref), holes, windows):
            w = round(t.GetTextWidth() / NM - 0.1, 2)
            if w < MIN_CHAR_W - 1e-9:
                hit = [w for w in windows if _box_circle_gap(box(t), w, LED_WINDOW_R) < LABEL_CLEAR]
                sys.exit(f"label {ctl!r} ({ref}) does not fit even at {MIN_CHAR_W} mm characters"
                         + (f": it crosses the LED window at {hit[0]}; name the column once with --label on the knob"
                            f" above and --no-label {ref}" if hit else ""))
            t.SetTextWidth(int(round(w * NM)))
        if t.GetTextWidth() != full:
            narrowed.append((ref, ctl, "%.2f mm characters" % (t.GetTextWidth() / NM)))
    for d in spare:
        board.Delete(d)
    return narrowed


def place_row_names(board, names, pots):
    """One exposed-copper row name per (row y, text), centred on the row's hole line ROW_NAME_DX left of its leftmost
    knob. Starts from the PEDALNAME text so the face and font match the title."""
    proto = [d for d in board.GetDrawings() if d.GetClass() == "PCB_TEXT" and d.GetText() == "PEDALNAME"][0]
    placed = []
    for row_y, text in names:
        xs = [F.face_x(sx) for _r, _c, sx, sy in pots if abs(sy - row_y) <= 0.5]
        if not xs:
            sys.exit(f"--row-name {text!r}: no knob on that row")
        t = _copy_text(board, proto)
        t.SetText(text)
        t.SetTextAngleDegrees(0)
        t.SetTextSize(pcbnew.VECTOR2I(int(ANNOT_W * NM), int(ANNOT_H * NM)))
        t.SetTextThickness(int(0.4 * NM))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        t.SetPosition(v(min(xs) - F.ROW_NAME_DX, row_y))
        if _box_circle_gap(box(t), (min(xs), row_y), KNOB_R) < LABEL_CLEAR:
            sys.exit(f"--row-name {text!r} runs under the knob at face x {min(xs)}: shorten it")
        placed.append((text, min(xs) - F.ROW_NAME_DX, row_y))
    return placed


def ink(t):
    """The (x0, y0, x1, y1) of a text's rendered glyphs; box() adds KiCad's line spacing above and below."""
    b = t.GetEffectiveTextShape().BBox()
    return (b.GetLeft() / NM, b.GetTop() / NM, b.GetRight() / NM, b.GetBottom() / NM)


def place_led_labels(board, specs, leds, pots):
    """One exposed-copper label per (spot, side, text) beside or above a template LED spot that has an LED. Returns
    (text, anchor x, anchor y) of each, for measuring after the save."""
    proto = [d for d in board.GetDrawings() if d.GetClass() == "PCB_TEXT" and d.GetText() == "PEDALNAME"][0]
    knobs = [(F.face_x(sx), sy) for _r, _c, sx, sy in pots]
    placed = []
    for spot, side, text in specs:
        lx, ly = F.LED_FACE[spot - 1]
        if (lx, ly) not in leds:
            sys.exit(f"--led-label {text!r}: no LED at spot {spot} (face x {lx})")
        t = _copy_text(board, proto)
        t.SetText(text)
        t.SetTextAngleDegrees(0)
        t.SetTextSize(pcbnew.VECTOR2I(int(ANNOT_W * NM), int(ANNOT_H * NM)))
        t.SetTextThickness(int(0.4 * NM))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        t.SetPosition(v(lx, ly))
        x0, y0, x1, y1 = ink(t)
        reach = LED_WINDOW_R + LED_LABEL_GAP
        dx, dy = {"left": (lx - reach - x1, ly - (y0 + y1) / 2), "right": (lx + reach - x0, ly - (y0 + y1) / 2),
                  "above": (lx - (x0 + x1) / 2, ly - reach - y1)}[side]
        t.Move(v(dx, dy))
        b = ink(t)
        hit = [k for k in knobs if _box_circle_gap(b, k, KNOB_R) < KNOB_CLEAR]
        if hit:
            sys.exit(f"--led-label {text!r} {side} of LED {spot} runs under the knob at face {hit[0]}: try another side")
        if not (BORDER[0] + LABEL_CLEAR <= b[0] and b[2] <= BORDER[2] - LABEL_CLEAR and b[3] <= BORDER[3] - LABEL_CLEAR):
            sys.exit(f"--led-label {text!r} {side} of LED {spot} reaches the border: shorten it or try another side")
        p = t.GetPosition()
        placed.append((text, p.x / NM, p.y / NM))
    return placed


def led_spots(board_text):
    """The template LED spots (face x, y) that have a through-hole LED behind them on the board. An LED anywhere
    else stops the build: the template has a glow-through trefoil only at its three spots."""
    spots = []
    for ref, bx, by in board_leds(board_text):
        face = (F.face_x(bx), by)
        hit = [s for s in F.LED_FACE if math.hypot(s[0] - face[0], s[1] - face[1]) <= 0.2]
        if not hit:
            sys.exit(f"LED {ref} at board ({bx:.2f}, {by:.2f}) is not on a template LED spot "
                     f"(board x {[F.FACE_MIRROR - s[0] for s in F.LED_FACE]}, y {F.LED_FACE[0][1]})")
        spots.append(hit[0])
    return sorted(set(spots))


def trefoil_parts(board, centre):
    """The nine items of the glow-through trefoil at a face spot: four F.Cu keepouts, three F.Mask leaves, the
    F.Mask centre dot and the B.Mask window."""
    near = lambda item: math.hypot(*(a - b for a, b in zip(mm(item.GetBoundingBox().Centre()), centre))) <= 4.0
    parts = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetLayer() == pcbnew.F_Cu and near(z)]
    parts += [d for d in board.GetDrawings() if d.GetClass() == "PCB_SHAPE" and near(d)
              and (d.GetLayer() == pcbnew.F_Mask or is_circle(d, pcbnew.B_Mask, 3.5))]
    if len(parts) != 9:
        sys.exit(f"expected 9 trefoil parts at {centre}, found {len(parts)}")
    return parts


def set_text(board, old: str, new: str) -> None:
    hits = [d for d in board.GetDrawings() if d.GetClass() == "PCB_TEXT" and d.GetText() == old]
    if len(hits) != 1:
        sys.exit(f"expected one {old!r} text in the template, found {len(hits)}")
    hits[0].SetText(new)


def measured_labels(pcb_path: Path, pots, names=()):
    """(text, x0, y0, x1, y1) of each pot's label, then of each gold row name or LED label, on the SAVED board, found
    by position (texts repeat)."""
    saved = pcbnew.LoadBoard(str(pcb_path))
    out = []
    for layer, spots in ((pcbnew.F_SilkS, [(F.face_x(sx), sy + F.LABEL_DY) for _r, _c, sx, sy in pots]),
                         (pcbnew.F_Mask, [(x, y) for _t, x, y in names])):
        texts = [d for d in saved.GetDrawings() if d.GetClass() == "PCB_TEXT" and d.GetLayer() == layer]
        rows = []
        for at in spots:
            t = min(texts, key=lambda d: math.hypot(mm(d.GetPosition())[0] - at[0], mm(d.GetPosition())[1] - at[1]))
            rows.append([t.GetText(), *(box(t) if layer == pcbnew.F_SilkS else ink(t))])   # gold text: its glyphs
        out.append(rows)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("board")
    ap.add_argument("out_dir")
    ap.add_argument("name")
    ap.add_argument("--title", required=True)
    ap.add_argument("--supply", default=None)
    ap.add_argument("--frame", action="append", default=[], help="comma-separated pot refs drawn inside one frame")
    ap.add_argument("--label", action="append", default=[], help="REF=TEXT: label this pot TEXT, not its Control")
    ap.add_argument("--no-label", action="append", default=[], help="comma-separated pot refs that get no label")
    ap.add_argument("--row-name", action="append", default=[], help="ROW=TEXT: a row name (row 1, 2 or 3)")
    ap.add_argument("--led-label", action="append", default=[],
                    help="SPOT:SIDE=TEXT: label LED spot 1-3 (player's left to right) on its left, right or above")
    ap.add_argument("--report", default=None)
    ap.add_argument("--force", action="store_true", help="overwrite an existing faceplate (never one open in KiCad)")
    a = ap.parse_args()

    out_dir = Path(a.out_dir)
    pcb = out_dir / (a.name + ".kicad_pcb")
    if any((out_dir / f"~{a.name}{ext}.lck").exists() for ext in (".kicad_pcb", ".kicad_pro")):
        sys.exit(f"{out_dir} is open in KiCad (lock file present); close it first")
    if pcb.exists() and not a.force:
        sys.exit(f"{pcb} exists and may hold hand edits; pass --force to overwrite it")

    board_text = Path(a.board).read_text()
    unknown = board_unsupported(board_text)
    if unknown:
        sys.exit("unsupported panel part(s), no faceplate hole or Tayda line for: "
                 + ", ".join(f"{r} ({lib})" for r, lib in unknown))
    pots = board_pots(board_text)
    off_row = [(r, sy) for r, _c, _x, sy in pots if min(abs(sy - row) for row in F.ROWS) > 0.5]
    if off_row:
        sys.exit("pot shaft(s) not on row 1, 2 or 3: " + ", ".join(f"{r} at y {y:.2f}" for r, y in off_row))
    known = {p[0] for p in pots}
    bad = [s for s in a.label if "=" not in s] + [s for s in a.row_name if s.split("=", 1)[0] not in ("1", "2", "3")
                                                  or "=" not in s]
    led_specs = []
    for s in a.led_label:
        head, _eq, text = s.partition("=")
        spot, _colon, side = head.partition(":")
        if not text or spot not in ("1", "2", "3") or side not in ("left", "right", "above"):
            bad.append(s)
        else:
            led_specs.append((int(spot), side, text))
    if bad:
        sys.exit("--label wants REF=TEXT, --row-name ROW=TEXT with ROW 1, 2 or 3, and --led-label SPOT:SIDE=TEXT with"
                 " SPOT 1-3 and SIDE left, right or above; got: " + ", ".join(bad))
    relabel = dict(s.split("=", 1) for s in a.label)
    unlabelled = {r.strip() for s in a.no_label for r in s.split(",") if r.strip()}
    names = [(F.ROWS[int(s.split("=", 1)[0]) - 1], s.split("=", 1)[1]) for s in a.row_name]
    stray = (set(relabel) | unlabelled) - known
    if stray:
        sys.exit("--label / --no-label name refs that are not pots: " + ", ".join(sorted(stray)))
    labelled = [(r, relabel.get(r, c), x, y) for r, c, x, y in pots if r not in unlabelled]
    leds = led_spots(board_text)
    by_ref = {p[0]: p for p in pots}
    groups = [[by_ref[r.strip()] for r in g.split(",")] for g in a.frame]
    polys = [frame_poly(g) for g in groups]
    poly_of = {p[0]: poly for g, poly in zip(groups, polys) for p in g}
    holes = [(F.face_x(sx), sy) for _r, _c, sx, sy in pots]

    copy_project(out_dir, a.name)
    board = pcbnew.LoadBoard(str(TEMPLATE_DIR / (TEMPLATE + ".kicad_pcb")))
    for spot in F.LED_FACE:
        if spot not in leds:
            for part in trefoil_parts(board, spot):
                board.Delete(part)
    remove_tool_holes(board)                # the template's, grouped with the holes set_holes replaces
    set_holes(board, holes)
    add_tool_holes(board, holes)
    narrowed = place_labels(board, labelled, poly_of, holes, leds)
    placed_names = place_row_names(board, names, pots) + place_led_labels(board, led_specs, leds, pots)
    for poly in polys:
        draw_frame(board, poly)
    set_text(board, "PEDALNAME", a.title)
    if a.supply:
        set_text(board, "9 VDC", a.supply)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(pcb))
    name_schematic(out_dir, a.name)

    drill = out_dir / (a.name + "-tayda-drill.txt")
    led_y = sorted(round(G.CENTRE[0] - (F.FACE_MIRROR - x), 4) for x, _y in leds)     # Tayda Y of each LED
    drill.write_text("\n".join(F.tayda_lines([(sx, sy) for _r, _c, sx, sy in pots], board_footswitches(board_text),
                                             led_y)) + "\n")

    labels, row_names = measured_labels(pcb, labelled, placed_names)
    msgs = check_face(pcb.read_text(), holes, leds, labels=labels, frames=polys, names=row_names)
    if a.report:
        Path(a.report).write_text(json.dumps({"pots": pots, "labels": labels, "names": row_names, "frames": polys,
                                              "holes": holes}))
    for ref, ctl, how in narrowed:
        print(f"label {ref} {ctl!r} did not fit on one full-size line: {how}")
    for m in msgs:
        print("FAIL", m)
    print("wrote", pcb, "and", drill, "-", "PASS" if not msgs else f"{len(msgs)} failure(s)")
    sys.exit(1 if msgs else 0)


if __name__ == "__main__":
    main()
