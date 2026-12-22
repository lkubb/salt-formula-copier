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
