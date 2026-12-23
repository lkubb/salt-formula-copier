import re

from conftest import REPO_ROOT


def _list_setting(name):
    """
    Returns the entries of a top-level list in copier.yml. The file has
    several documents and `!include` tags, hence no YAML loader.
    """
    text = (REPO_ROOT / "copier.yml").read_text(encoding="utf-8")
    block = re.search(rf"^{name}:\n((?:[ \t]+.*\n|\n)+)", text, re.MULTILINE)
    assert block, f"{name} not found in copier.yml"
    entries = re.findall(r"^\s+-\s+(.+)$", block.group(1), re.MULTILINE)
    return [entry.strip().strip("'\"") for entry in entries]


def test_skip_if_exists_patterns_do_not_depend_on_answers():
    """
    When a project has deleted a file of the template, Copier renders these
    patterns with an empty context during an update (before the answers are
    loaded). A pattern built from an answer then matches something else or
    nothing, which merges template changes into a file that should have been
    skipped or silently drops the project's changes to it.
    """
    patterns = _list_setting("_skip_if_exists")
    assert "README.rst" in patterns
    templated = [pattern for pattern in patterns if "{=" in pattern or "{!" in pattern]
    assert not templated


def test_extension_modules_are_only_rendered_by_a_copy():
    assert '{!- if _copier_operation != "copy" !}_*/*.py{!- endif !}' in _list_setting(
        "_exclude"
    )
