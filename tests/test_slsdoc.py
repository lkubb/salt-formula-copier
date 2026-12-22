import pytest

CONTENTS = ".. contents::\n   :local:\n"


@pytest.fixture
def render(slsdoc, tmp_path):
    """
    Write state files (path -> docstring or None) below a formula root
    and render their documentation with the given renderer.
    """

    def _render(files, renderer):
        root = tmp_path / "frm"
        for path, doc in files.items():
            sls = root / path
            sls.parent.mkdir(parents=True, exist_ok=True)
            head = "" if doc is None else "{#-\n" + doc + "\n#}\n\n"
            sls.write_text(f"# vim: ft=sls\n\n{head}test: test.nop\n")
        slsdoc.SaltAutodoc(
            base=root,
            rendr=renderer,
            registry=slsdoc.StateRegistry(),
            include_empty=True,
        ).run()
        return tmp_path / "docs"

    return _render


def test_single_configured_description_is_verbatim(slsdoc, tmp_path, render):
    # generated projects configure a description that brings its own
    # table of contents, it must not be wrapped in the template
    files = {"init.sls": "    Title\n\n    Body.", "package/init.sls": "    Pkg."}
    rend = slsdoc.SingleRenderer(
        basedir=tmp_path, header="States", description="Custom {text}.\n"
    )
    out = (render(files, rend) / "ref" / "states.rst").read_text()
    assert out.startswith("States\n======\n\nCustom {text}.\n\n\n")
    assert CONTENTS not in out


def test_single_documented_init_is_rendered_through_template(slsdoc, tmp_path, render):
    files = {"init.sls": "    Title\n\n    Body.", "package/init.sls": "    Pkg."}
    out = render(files, slsdoc.SingleRenderer(basedir=tmp_path))
    out = (out / "ref" / "states.rst").read_text()
    assert out.startswith(f"Title\n=====\n\nBody.\n\n{CONTENTS}\n\n")


@pytest.mark.parametrize("doc", (None, "    Title only"))
def test_single_init_without_description_uses_default(slsdoc, tmp_path, render, doc):
    files = {"init.sls": doc, "package/init.sls": "    Pkg."}
    out = render(files, slsdoc.SingleRenderer(basedir=tmp_path))
    out = (out / "ref" / "states.rst").read_text()
    assert f"\n\nThe following states are found in this formula:\n\n{CONTENTS}" in out


def test_description_template_option(slsdoc, tmp_path, render):
    files = {"init.sls": None, "package/init.sls": "    Pkg."}
    rend = slsdoc.SingleRenderer(
        basedir=tmp_path,
        default_description="States of {where}.",
        description_template="{text} [{where}]",
    )
    out = (render(files, rend) / "ref" / "states.rst").read_text()
    assert "States of this formula. [this formula]\n" in out
    assert CONTENTS not in out


DEPTH_FILES = {
    "settings/init.sls": None,
    "settings/a/init.sls": "    A settings\n\n    About A.",
    "settings/a/x.sls": "    Does x.",
    # a third state besides init and clean would be hidden (avoid_init_dup)
    "settings/a/z.sls": "    Does z.",
    "settings/a/clean.sls": "    Undoes x.",
    "settings/b/y.sls": "    Does y.",
}


def test_depth_renders_into_missing_directories(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(DEPTH_FILES, rend) / "states"
    assert sorted(str(p.relative_to(out)) for p in out.rglob("*")) == [
        "index.rst",
        "settings",
        "settings/a.rst",
        "settings/b.rst",
        "settings/index.rst",
    ]


def test_depth_index_has_toctree_but_no_local_contents(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    index = (
        render(DEPTH_FILES, rend) / "states" / "settings" / "index.rst"
    ).read_text()
    assert index.startswith(
        "Settings\n========\n\nThe following states are found in settings:\n"
    )
    assert ".. toctree::" in index
    assert CONTENTS not in index


def test_depth_leaf_pages_have_local_contents(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(DEPTH_FILES, rend) / "states" / "settings"
    documented = (out / "a.rst").read_text()
    assert documented.startswith(f"A settings\n==========\n\nAbout A.\n\n{CONTENTS}")
    default = (out / "b.rst").read_text()
    assert default.startswith(
        f"B\n=\n\nThe following states are found in settings.b:\n\n{CONTENTS}"
    )


def test_depth_single_opts_are_merged_into_defaults(slsdoc, tmp_path, render):
    defaults = dict(slsdoc.DepthRenderer.default_opts["single_opts"])
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path,
        max_depth=1,
        target="docs/states",
        single_opts={"clean": True},
    )
    assert rend.opts["single_opts"] == defaults | {"clean": True}
    assert slsdoc.DepthRenderer.default_opts["single_opts"] == defaults

    page = (render(DEPTH_FILES, rend) / "states" / "settings" / "a.rst").read_text()
    # still relative to the page (cut_prefix) and without the formula root
    assert "\nx\n-\nDoes x.\n" in page
    assert "\nclean\n-----\nUndoes x.\n" in page
    assert "frm." not in page and "settings.a" not in page


def test_depth_files_end_with_a_single_newline(slsdoc, tmp_path, render):
    # the empty lines following each state would trip end-of-file fixers
    files = DEPTH_FILES | {"settings/c/init.sls": "    C settings"}
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    pages = sorted((render(files, rend) / "states").rglob("*.rst"))
    assert len(pages) == 5
    for page in pages:
        text = page.read_text()
        assert text.endswith("\n") and not text.endswith("\n\n"), page
    # a page without any listed state ends after its description
    assert pages[-2].name == "c.rst"
    assert pages[-2].read_text().endswith(f"settings.c:\n\n{CONTENTS}")


def test_single_trailing_newlines_are_kept_by_default(slsdoc, tmp_path, render):
    # the rendered file is inserted into the readme, keep it stable
    files = {"init.sls": None, "package/init.sls": "    Pkg."}
    out = render(files, slsdoc.SingleRenderer(basedir=tmp_path, header="States"))
    assert (out / "ref" / "states.rst").read_text().endswith("\nPkg.\n\n\n")


def test_single_trailing_newlines_can_be_trimmed(slsdoc, tmp_path, render):
    files = {"init.sls": None, "package/init.sls": "    Pkg."}
    rend = slsdoc.SingleRenderer(
        basedir=tmp_path, header="States", trim_trailing_newlines=True
    )
    out = (render(files, rend) / "ref" / "states.rst").read_text()
    assert out.endswith("\nPkg.\n") and not out.endswith("\n\n")


def test_seven_char_headings_do_not_look_like_conflict_markers(
    slsdoc, tmp_path, render
):
    # `=======` on its own line is what merge conflict checks look for
    files = {
        "rosetta/install.sls": "    Installs it.",
        "rosetta/another.sls": "    Does more.",
        "display/a.sls": "    Seven characters with the filename suffix.",
        "display/b.sls": "    Second one.",
    }
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path, max_depth=1, single_opts={"sub_heading_char": "="}
    )
    out = render(files, rend) / "ref" / "states"
    page = (out / "rosetta.rst").read_text()
    assert page.startswith("Rosetta\n========\n\n")
    assert "\ninstall\n========\n" in page
    assert "\nanother\n========\n" in page
    for path in out.rglob("*.rst"):
        assert "=======" not in path.read_text().splitlines(), path
    # other lengths and characters are left alone
    assert "\na\n=\n" in (out / "display.rst").read_text()
    index = slsdoc.SingleRenderer(
        basedir=tmp_path, header="Seven77", main_heading_char="-"
    )
    render(files, index)
    assert (
        (tmp_path / "docs/ref/states.rst").read_text().startswith("Seven77\n-------\n")
    )
