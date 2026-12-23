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


def _questions():
    """
    Yields the name and the raw definition of each question in copier.yml
    and the included files.
    """
    files = [REPO_ROOT / "copier.yml", *sorted((REPO_ROOT / "questions").glob("*.yml"))]
    for file in files:
        text = file.read_text(encoding="utf-8")
        yield from re.findall(
            r"^([a-z][a-z0-9_]*):\n((?:[ \t]+.*\n|\n)+)", text, re.MULTILINE
        )


def test_questions_with_an_ask_condition_have_a_default():
    """
    A question that is not asked records its default. Without one, nothing is
    recorded and the variable is undefined when rendering. `when: false`
    computes a value that is never recorded, `ask` has no meaning there.
    """
    hidden = {
        name: definition
        for name, definition in _questions()
        if re.search(r"^\s+ask:", definition, re.MULTILINE)
    }
    assert {"copyright_begin", "settings_types", "source_url"} <= set(hidden)
    for name, definition in hidden.items():
        assert re.search(r"^\s+default:", definition, re.MULTILINE), name
        assert not re.search(r"^\s+when: false$", definition, re.MULTILINE), name


def test_copyright_begin_is_recorded_and_reads_the_legacy_key():
    """
    The year is a recorded answer that is never asked for. Projects created
    before that carry it as `copyright_begin_recorded` only: without the
    fallback in the default, their next update records the current year.
    """
    text = (REPO_ROOT / "questions" / "base_project_meta.yml").read_text(
        encoding="utf-8"
    )
    block = re.search(r"^copyright_begin:\n((?:[ \t]+.*\n)+)", text, re.MULTILINE)
    assert block, "copyright_begin not found"
    question = block.group(1)
    assert re.search(r"^\s+ask: false$", question, re.MULTILINE)
    assert not re.search(r"^\s+when:", question, re.MULTILINE)
    assert re.search(r"^\s+default: .*copyright_begin_recorded", question, re.MULTILINE)
    assert "copyright_begin_init" not in text
    answers_file = REPO_ROOT / "common" / "{= _copier_conf.answers_file =}.jinja"
    assert "copyright_begin" not in answers_file.read_text(encoding="utf-8")


def test_extension_modules_are_only_rendered_by_a_copy():
    assert '{!- if _copier_operation != "copy" !}_*/*.py{!- endif !}' in _list_setting(
        "_exclude"
    )
