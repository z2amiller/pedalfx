import json
import subprocess
import pytest
from pedalfleet import kit as kitmod
from pedalfleet.paths import KIT_DIR


def test_real_kit_loads():
    k = kitmod.load_kit(KIT_DIR)
    assert k.version == 2
    assert k.rules_block.startswith("# --- pedalfx fleet rules v2 begin")
    assert k.rules_block.endswith("# --- pedalfx fleet rules v2 end ---\n")
    assert "(version 1)" not in k.rules_block
    assert k.fragment["board"]["design_settings"]["defaults"]["silk_text_size_h"] == 0.8
    classes = {a["component_class"] for a in k.fragment["component_class_settings"]["assignments"]}
    assert classes == {"Pot", "Jack", "Switch", "Tall"}
    assert "*-backups" in k.gitignore and "fp-info-cache" in k.gitignore


def test_kit_gitignore_keeps_python_bytecode_out_of_a_repo(tmp_path):
    """The fab hook stages everything a .gitignore lets through, at any depth of the project."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text(kitmod.load_kit(KIT_DIR).gitignore, encoding="utf-8")
    for leftover in ("__pycache__/gen.cpython-314.pyc", "tools/__pycache__/gen.cpython-314.pyc"):
        # No global excludes file, so a developer's own ignore list cannot pass this for the kit.
        ignored = subprocess.run(["git", "-c", "core.excludesFile=/dev/null", "-C", str(tmp_path),
                                  "check-ignore", "-q", leftover])
        assert ignored.returncode == 0, f"{leftover} is not ignored"


def test_kit_without_markers_is_rejected(tmp_path):
    (tmp_path / "fleet.kicad_dru").write_text("(version 1)\n(rule \"x\" (constraint clearance (min 1mm)))\n")
    (tmp_path / "design_settings.json").write_text(json.dumps({}))
    (tmp_path / "gitignore").write_text("")
    with pytest.raises(ValueError):
        kitmod.load_kit(tmp_path)
