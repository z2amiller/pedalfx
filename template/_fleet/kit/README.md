# Fleet kit

Everything in this directory is stamped into every template and board by
`pedal-fleet apply`. Edit here, never in a template.

| file                   | goes to                                                                                 | what it does                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ---------------------- | --------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fleet.kicad_dru`      | `<project>.kicad_dru`, between the `# --- pedalfx fleet rules vN begin/end ---` markers | pot and jack silkscreen may cross the board edge, mask, copper and other silk; pot pads may sit 0.2 mm apart; jack courtyards may overlap each other; reference and value fields must be at least 0.8 mm high and 0.15 mm thick on silk; pot text at 0.75 mm is tolerated; `Tall` parts are disallowed inside a `BACKPACK_KEEPOUT` rule area                                                                                            |
| `design_settings.json` | `<project>.kicad_pro`                                                                   | silk defaults 0.8 × 0.8 × 0.15 mm with 0.15 mm lines, fab 0.8 × 0.8 × 0.15 mm, "apply board defaults to footprint fields" on (so placed footprints' references and values take these sizes; footprint text and freeform text keep their own), component classes `Pot` (RV\*), `Jack` (audio and DC jacks, by footprint: see below), `Switch` (SW\*), `Tall` (pot, switch, Neutrik, 3PDT, radial electrolytic and pin-socket footprints) |
| `gitignore`            | `.gitignore` in every template (boards only when they have none)                        | KiCad's ignore set, plus its local history (`.history`) and Python `__pycache__` folders; KiCad also honours it when instantiating a template, so backups and caches never copy                                                                                                                                                                                                                                                         |

Rules written by hand in a board's `.kicad_dru` **outside** the markers are kept
and, because later rules win, override the fleet block.

## Class `Jack`

`Jack` covers audio and DC jacks only. Its rules hide two kinds of report: two
jacks whose courtyards overlap (J102 and J104 nest on the 125B templates), and
silk problems around a jack. Headers, JST plugs, USB-C, RJ45 and RF connectors
stay out of it, so a header placed inside a jack is reported. Kit v1 gave the
class to every `J*` reference and hid exactly that (kicad-v2mnf).

| jack                    | footprint                                                              |
| ----------------------- | ---------------------------------------------------------------------- |
| Neutrik NMJ6HCD2        | `Effects_Footprints:Neutrik_NMJ6HCD2`                                  |
| the same, KiCad library | `Connector_Audio:Jack_6.35mm_Neutrik_NMJ6HCD2_Horizontal`              |
| Neutrik NYS215          | `Audio_Module:NYS215`                                                  |
| Tayda PJ-602B 6.35 mm   | `ProPrj_125B Jacks Simple_2025-04-26:JACK 6.35 STEREO (PJ-602B) TAYDA` |
| Wuerth 6941xx DC barrel | `Connector_BarrelJack:BarrelJack_Wuerth_6941xx301002`                  |
| Tayda A-4118 DC barrel  | `ProPrj_125B Jacks Simple_2025-04-26:TAYDA 2.1MM A-4118`               |

These are all the jacks on the fleet's boards as of 2026-12-15. A new one needs
its own assignment in `design_settings.json` and an entry in `JACKS` in
`tests/test_integration_kicad.py`. The name must match the board file, library
nickname included. A jack that is missing here only brings its own reports back;
it hides nothing.

## Changing the kit

1. Edit the rules or settings here, with a test that fails first.
1. Raise `vN` in both markers of `fleet.kicad_dru`, and in `tests/test_kit.py`.
1. When you drop or rewrite a class assignment, move the old one to
   `retired_assignments` in `design_settings.json`. `apply` keeps assignments it
   doesn't know, because a board may have its own, so it removes only the ones
   listed there.
1. Compare design-rule reports on copies of the boards, before and after:
   `drc --save`, then `drc --baseline`.
1. Give a board the new kit when it is next changed: `pedal-fleet apply <board>`
   with KiCad closed, then `drc`. Ask before `--templates` or `--boards`, which
   edit every project at once.

## Checklist: a new template type

1. In KiCad, create a project from the closest existing template and build the
   board content: outline on Edge.Cuts, enclosure marks on User.2–User.4, named
   rule areas (`BACKPACK_KEEPOUT`, `PUMP_KEEPOUT`, …), the power sub-sheet.
1. Set the title-block revision to the sentinel `X.Y` so derived boards must set
   a real one before the fab hooks pass.
1. Save and quit KiCad (pedal-fleet refuses to touch a project KiCad has open).
1. `cd ~/Documents/repos/pedalfx/template/_fleet && uv run pedal-fleet new-template <Name> --from <project dir> --title "…" --description "…"`
1. `uv run pedal-fleet drc --templates --fail-on error` — must be clean.
1. `git add template/<Name> && git commit`.
1. In KiCad, File → New Project from Template → pick it → confirm the new
   project has `<new>.kicad_dru`, Board Setup → Text & Graphics shows
   0.8/0.8/0.15 with "apply defaults to footprint fields" ticked, and Component
   Classes lists Pot, Jack, Switch, Tall.
