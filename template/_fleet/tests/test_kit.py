import json
import subprocess
import pytest
from pedalfleet import kit as kitmod
from pedalfleet.paths import KIT_DIR

# No global excludes file, so a developer's own ignore list cannot pass a test for the kit.
GIT = ["git", "-c", "core.excludesFile=/dev/null", "-c", "user.name=t", "-c", "user.email=t@example.com"]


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
    subprocess.run([*GIT, "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text(kitmod.load_kit(KIT_DIR).gitignore, encoding="utf-8")
    for leftover in ("__pycache__/gen.cpython-314.pyc", "tools/__pycache__/gen.cpython-314.pyc"):
        ignored = subprocess.run([*GIT, "-C", str(tmp_path), "check-ignore", "-q", leftover])
        assert ignored.returncode == 0, f"{leftover} is not ignored"


def test_kit_gitignore_keeps_kicad_local_history_out_of_a_repo(tmp_path):
    """KiCad's local history is a git repo of its own; staged, it is a submodule pointer to nowhere."""
    subprocess.run([*GIT, "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text(kitmod.load_kit(KIT_DIR).gitignore, encoding="utf-8")
    for history in (tmp_path / ".history", tmp_path / "face-Board" / ".history"):
        history.mkdir(parents=True)
        subprocess.run([*GIT, "init", "-q", str(history)], check=True)
        (history / "README.txt").write_text("a snapshot\n", encoding="utf-8")
        subprocess.run([*GIT, "-C", str(history), "add", "-A"], check=True)
        subprocess.run([*GIT, "-C", str(history), "commit", "-q", "-m", "snapshot"], check=True)
    subprocess.run([*GIT, "-C", str(tmp_path), "add", "-A"], check=True, capture_output=True)
    staged = subprocess.run([*GIT, "-C", str(tmp_path), "ls-files"], check=True, capture_output=True, text=True)
    assert staged.stdout.split() == [".gitignore"]


def test_kit_without_markers_is_rejected(tmp_path):
    (tmp_path / "fleet.kicad_dru").write_text("(version 1)\n(rule \"x\" (constraint clearance (min 1mm)))\n")
    (tmp_path / "design_settings.json").write_text(json.dumps({}))
    (tmp_path / "gitignore").write_text("")
    with pytest.raises(ValueError):
        kitmod.load_kit(tmp_path)
