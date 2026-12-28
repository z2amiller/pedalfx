#!/usr/bin/env python3
"""Build Full1590XXTemplate's source project (fx-Full1590XX) in a scratch dir.

Stages:
  sheets  clone Full125Template (which brings the BP101 power backpack), upgrade the sheets to KiCad 10 and title
          the root sheet.
  board   rewrite the board with fx-L7's 1590XX mechanics (board_full1590xx.py, under KiCad's python), heal the
          outline with the fleet's fixer, then run check_full1590xx.py.
  all     both.

Spec: ~/Claude/docs/superpowers/specs/2026-11-19-1590xx-template-design.md.  Install the result with
`pedal-fleet new-template` (see the plan).

usage: gen_full1590xx.py --scratch DIR [--stage sheets|board|all]
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE.parent
sys.path.insert(0, str(HERE))

KICAD_CLI = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
KICAD_PYTHON = "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3"
# (pcbgen.KICAD_PYTHON's value: pcbgen itself imports pcbnew, which this stdlib script cannot)
FULL125 = TEMPLATES / "Full125Template"
FLEET = TEMPLATES / "_fleet"
PROJECT = "fx-Full1590XX"
TITLE = "1590XX Full Board Setup"


def _run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def build_sheets(scratch: Path) -> None:
    """Clone Full125Template into scratch/fx-Full1590XX, upgrade its sheets and title the root sheet."""
    scratch = Path(scratch)
    proj = scratch / PROJECT
    if proj.exists():
        shutil.rmtree(proj)
    scratch.mkdir(parents=True, exist_ok=True)
    _run(["uv", "run", "pedal-fleet", "clone", PROJECT, "--from", str(FULL125), "--dest", str(proj),
          "--no-git", "--no-process-check"], cwd=FLEET)
    root, setup = proj / f"{PROJECT}.kicad_sch", proj / "board_setup.kicad_sch"
    for sheet in (root, setup):
        _run([KICAD_CLI, "sch", "upgrade", str(sheet)])
    rt = root.read_text()
    assert "(title_block" not in rt, "Full125's root sheet unexpectedly has a title block"
    p = rt.index("\t(lib_symbols")
    rt = rt[:p] + f'\t(title_block\n\t\t(title "{TITLE}")\n\t\t(company "z2amiller")\n\t)\n' + rt[p:]
    root.write_text(rt)


def build_board(scratch: Path) -> list:
    """Rewrite scratch/fx-Full1590XX's board for the 1590XX and return check_full1590xx's failures (empty = pass).

    fx-L7's top edge, copied verbatim, has two collinear segments; the fleet's own outline fixer merges them so new
    boards start with a clean outline audit."""
    from check_full1590xx import check
    proj = Path(scratch) / PROJECT
    _run([KICAD_PYTHON, str(HERE / "board_full1590xx.py"), str(proj)])
    _run(["uv", "run", "pedal-fleet", "outline", "--fix", "--no-process-check", str(proj)], cwd=FLEET)
    return check(proj / f"{PROJECT}.kicad_pcb", proj)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scratch", required=True, type=Path)
    ap.add_argument("--stage", choices=["sheets", "board", "all"], default="all")
    a = ap.parse_args()
    if a.stage in ("sheets", "all"):
        build_sheets(a.scratch)
    if a.stage in ("board", "all"):
        fail = build_board(a.scratch)
        for f in fail:
            print("FAIL", f)
        print("check:", "FAIL" if fail else "PASS", f"({len(fail)} failures)")
        sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
