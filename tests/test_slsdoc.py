import subprocess
import sys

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
        ".. _frm.settings:\n\n"
        "Settings\n========\n\nThe following states are found in settings:\n"
    )
    assert ".. toctree::" in index
    assert CONTENTS not in index


def test_depth_leaf_pages_have_local_contents(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(DEPTH_FILES, rend) / "states" / "settings"
    documented = (out / "a.rst").read_text()
    assert documented.startswith(
        f".. _frm.settings.a:\n\nA settings\n==========\n\nAbout A.\n\n{CONTENTS}"
    )
    default = (out / "b.rst").read_text()
    assert default.startswith(
        ".. _frm.settings.b:\n\n"
        f"B\n=\n\nThe following states are found in settings.b:\n\n{CONTENTS}"
    )


def test_depth_single_opts_are_merged_into_defaults(slsdoc, tmp_path, render):
    defaults = dict(slsdoc.DepthRenderer.default_opts["single_opts"])
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path,
        max_depth=1,
        target="docs/states",
        single_opts={"clean": True, "label_states": False},
    )
    assert rend.opts["single_opts"] == defaults | {
        "clean": True,
        "label_states": False,
    }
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
    assert page.startswith(".. _frm.rosetta:\n\nRosetta\n========\n\n")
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


@pytest.mark.parametrize("comment", ("", "\n", "\n    \n"))
def test_empty_leading_comment(slsdoc, comment):
    assert slsdoc.SaltAutodoc(base=".").parse(comment) == ""


def test_empty_leading_comment_is_rendered_as_undocumented(slsdoc, tmp_path, render):
    root = tmp_path / "frm"
    (root / "package").mkdir(parents=True)
    (root / "init.sls").write_text("{#-\n#}\n\ninclude:\n  - .package\n")
    (root / "package" / "init.sls").write_text("{#\n\n#}\ntest: test.nop\n")
    out = render({}, slsdoc.SingleRenderer(basedir=tmp_path, header="States"))
    assert "\nfrm.package\n-----------\n\n" in (out / "ref/states.rst").read_text()


def test_whitespace_only_lines_do_not_affect_dedent(slsdoc):
    comment = "\n    First.\n  \n    Second.\n        Nested.\n      \n"
    parsed = slsdoc.SaltAutodoc(base=".").parse(comment)
    assert parsed == "First.\n\nSecond.\n    Nested."


def test_auto_sort_list(slsdoc):
    init = "# vim: ft=sls\n\ninclude:\n  - .package\n{%- if x %}\n  - .config\n{%- endif %}\n  - .service\n"
    assert slsdoc.auto_sort_list(init) == [
        "init",
        "clean",
        "package",
        "config",
        "service",
    ]
    # a root init.sls is not required to include anything
    assert slsdoc.auto_sort_list("test: test.nop\n") == ["init", "clean"]


@pytest.mark.parametrize("file_first", (True, False))
def test_state_file_next_to_directory_of_same_name(slsdoc, tmp_path, file_first):
    # `x.sls` and `x/y.sls` are the states `x` and `x.y`
    paths = ["pkg.sls", "pkg/init.sls", "pkg/repo.sls", "pkg/key.sls", "other.sls"]
    if not file_first:
        paths.reverse()
    reg = slsdoc.StateRegistry()
    for path in paths:
        reg.register(slsdoc.State(path, f"Doc of {path}.", "frm"))

    # the file is what `pkg` refers to, it shadows pkg/init.sls
    assert reg.lookup("pkg").path.name == "pkg.sls"
    assert reg.lookup(("pkg", "init")).path.name == "pkg.sls"
    assert ("pkg", "init") not in reg.states
    assert [str(x) for x in reg.dump()] == ["other", "pkg", "pkg.key", "pkg.repo"]

    rend = slsdoc.SingleRenderer(basedir=tmp_path, header="States")
    rend.render(reg)
    out = (tmp_path / "docs/ref/states.rst").read_text()
    assert "\nfrm.pkg\n-------\nDoc of pkg.sls.\n" in out
    assert "\nfrm.pkg.repo\n------------\nDoc of pkg/repo.sls.\n" in out
    assert "pkg/init.sls" not in out

    slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1).render(reg)
    page = (tmp_path / "docs/ref/states/pkg.rst").read_text()
    assert page.startswith(".. _frm.pkg:\n\nDoc of pkg.sls.\n===============\n")


@pytest.mark.parametrize(
    "ignore,path,expected",
    (
        (["config"], "config/file.sls", True),
        (["config"], "config.sls", True),
        (["config/"], "config/sub/file.sls", True),
        (["config"], "configsync/init.sls", False),
        (["config"], "configsync.sls", False),
        (["config"], "sub/config/file.sls", False),
        (["package/repo"], "package/repo/init.sls", True),
        (["package/repo"], "package/repo.sls", True),
        (["package/repo"], "package/repository/init.sls", False),
        (["package/repo.sls"], "package/repo.sls", True),
        (["package/repo.sls"], "package/repo/init.sls", False),
        (["_mapdata", "_require"], "_require/x.sls", True),
        ([""], "config/file.sls", False),
        ([], "config/file.sls", False),
    ),
)
def test_ignore_matches_path_segments(slsdoc, ignore, path, expected):
    doc = slsdoc.SaltAutodoc(base=".", ignore=ignore)
    assert doc.is_ignored(slsdoc.Path(path)) is expected


def _stale_tree(tmp_path):
    states = tmp_path / "docs" / "states"
    for path in ("old.rst", "gone/page.rst", "gone/deeper/x.rst", "notes/keep.txt"):
        (states / path).parent.mkdir(parents=True, exist_ok=True)
        (states / path).write_text("stale\n")
    (states / "settings" / "a").mkdir(parents=True)
    return states


def _tree(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_depth_removes_stale_pages(slsdoc, tmp_path, render):
    states = _stale_tree(tmp_path)
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    render(DEPTH_FILES, rend)
    # pages of states that are gone and empty directories are removed,
    # everything that is not a page stays
    assert _tree(states) == [
        "index.rst",
        "notes",
        "notes/keep.txt",
        "settings",
        "settings/a.rst",
        "settings/b.rst",
        "settings/index.rst",
    ]
    # nothing outside of the target directory is touched
    assert (tmp_path / "frm" / "settings" / "init.sls").exists()


def test_depth_stale_pages_can_be_kept(slsdoc, tmp_path, render):
    states = _stale_tree(tmp_path)
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path, max_depth=1, target="docs/states", remove_stale=False
    )
    render(DEPTH_FILES, rend)
    tree = _tree(states)
    assert {"old.rst", "gone/page.rst", "gone/deeper/x.rst", "settings/a"} <= set(tree)
    assert "settings/a.rst" in tree


INDEX_FILES = DEPTH_FILES | {
    "init.sls": "    The formula\n\n    About the formula.",
    "services.sls": "    Manages services.",
    "clean.sls": "    Undoes everything.",
    "settings/timezone.sls": "    Sets the timezone.",
    "settings/locale.sls": "    Sets the locale.",
}


def test_depth_index_lists_the_states_of_its_directory(slsdoc, tmp_path, render):
    # they are not part of any leaf page
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(INDEX_FILES, rend) / "states"
    assert (out / "settings" / "index.rst").read_text() == (
        ".. _frm.settings:\n\n"
        "Settings\n========\n\nThe following states are found in settings:\n\n\n"
        ".. toctree::\n   :maxdepth: 4\n   :caption: Contents:\n\n   a\n   b\n"
        "\n\n"
        ".. _frm.settings.locale:\n\n"
        "locale\n------\nSets the locale.\n\n\n"
        ".. _frm.settings.timezone:\n\n"
        "timezone\n--------\nSets the timezone.\n"
    )
    # init is the heading and description, clean follows single_opts.
    # Exactly one more state next to init and clean is still listed.
    assert (out / "index.rst").read_text() == (
        ".. _frm:\n\n"
        "The formula\n===========\n\nAbout the formula.\n\n\n"
        ".. toctree::\n   :maxdepth: 4\n   :caption: Contents:\n\n   settings/index\n"
        "\n\n"
        ".. _frm.services:\n\n"
        "services\n--------\nManages services.\n"
    )
    for page in ("a.rst", "b.rst"):
        text = (out / "settings" / page).read_text()
        assert "timezone" not in text and "services" not in text


def test_depth_index_states_follow_single_opts(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path,
        max_depth=1,
        target="docs/states",
        single_opts={
            "clean": True,
            "cut_prefix": False,
            "trim_trailing_newlines": False,
        },
    )
    out = render(INDEX_FILES, rend) / "states"
    root = (out / "index.rst").read_text()
    assert root.endswith(
        "   settings/index\n\n\n"
        ".. _frm.services:\n\n"
        "services\n--------\nManages services.\n\n\n"
        ".. _frm.clean:\n\n"
        "clean\n-----\nUndoes everything.\n\n\n"
    )
    settings = (out / "settings" / "index.rst").read_text()
    assert "\nsettings.timezone\n-----------------\n" in settings


def test_depth_index_without_own_states_ends_with_toctree(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(DEPTH_FILES, rend) / "states"
    root = (out / "index.rst").read_text()
    assert root.endswith("   :caption: Contents:\n\n   settings/index\n")
    assert (out / "settings" / "index.rst").read_text().endswith("\n   a\n   b\n")


def test_depth_index_with_filtered_states_ends_with_toctree(slsdoc, tmp_path, render):
    # clean states are not listed by default
    files = DEPTH_FILES | {"settings/clean.sls": "    Resets all settings."}
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(files, rend) / "states"
    assert (out / "settings" / "index.rst").read_text().endswith("\n   a\n   b\n")


def test_depth_index_does_not_list_a_file_named_like_a_directory(
    slsdoc, tmp_path, render
):
    # settings/a.sls is what the page of settings/a/ is about
    files = INDEX_FILES | {"settings/a.sls": "    A as a file\n\n    Shadows init."}
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(files, rend) / "states" / "settings"
    index = (out / "index.rst").read_text()
    assert "A as a file" not in index and "Shadows init." not in index
    assert index.endswith("timezone\n--------\nSets the timezone.\n")
    assert (
        (out / "a.rst")
        .read_text()
        .startswith(".. _frm.settings.a:\n\nA as a file\n===========\n")
    )


def test_single_labels_are_optional(slsdoc, tmp_path, render):
    files = {"init.sls": "    Title\n\n    Body.", "package/init.sls": "    Pkg."}
    out = render(files, slsdoc.SingleRenderer(basedir=tmp_path))
    assert ".. _" not in (out / "ref" / "states.rst").read_text()

    rend = slsdoc.SingleRenderer(
        basedir=tmp_path, label_states=True, state_rst_directive="state"
    )
    text = (render(files, rend) / "ref" / "states.rst").read_text()
    assert text.startswith(".. _frm:\n\nTitle\n=====\n")
    # the root init is both the page and a listed state
    assert text.count(".. _frm:\n") == 1
    assert (
        ".. state:: frm.package\n\n.. _frm.package:\n\nfrm.package\n-----------\n"
    ) in text


LINK_FILES = INDEX_FILES | {
    "settings/a/x.sls": (
        "    Does x.\n\n"
        "    Other page: `frm.settings.b.y`_, in an index: `frm.settings.timezone`_,\n"
        "    a directory: `frm.settings`_, the root: `frm`_, same page: `frm.settings.a.z`_,\n"
        "    its own page: `frm.settings.a`_, not listed: `frm.settings.a.clean`_ and\n"
        "    `frm.clean`_.\n\n"
        "    Left alone: `frm.nope`_, `other.state`_, `a link <https://example.com>`_,\n"
        "    ``frm.settings.b.y`_`` and `frm.settings.b.y`__."
    ),
    "services.sls": "    Manages services, see `frm.settings.a.x`_ and `frm.pkg.install`_.",
    # install is not listed (avoid_init_dup)
    "pkg/init.sls": "    Pkg.",
    "pkg/install.sls": "    Installs it.",
    "pkg/clean.sls": "    Removes it after `frm.services`_.",
}


def test_depth_links_states_on_other_pages(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(basedir=tmp_path, max_depth=1, target="docs/states")
    out = render(LINK_FILES, rend) / "states"
    page = (out / "settings" / "a.rst").read_text()
    assert (
        "Other page: :ref:`frm.settings.b.y <frm.settings.b.y>`, in an index: "
        ":ref:`frm.settings.timezone <frm.settings.timezone>`,\n"
        "a directory: :ref:`frm.settings <frm.settings>`, the root: :ref:`frm <frm>`, "
        "same page: `frm.settings.a.z`_,\n"
        "its own page: `frm.settings.a`_, not listed: "
        ":doc:`frm.settings.a.clean <a>` and\n"
        ":doc:`frm.clean <../index>`.\n\n"
        "Left alone: `frm.nope`_, `other.state`_, `a link <https://example.com>`_,\n"
        "``frm.settings.b.y`_`` and `frm.settings.b.y`__.\n"
    ) in page
    # every target that is kept as it is exists on the page
    assert ".. _frm.settings.a.z:\n" in page and ".. _frm.settings.a:\n" in page

    index = (out / "index.rst").read_text()
    assert (
        "Manages services, see :ref:`frm.settings.a.x <frm.settings.a.x>` and "
        ":doc:`frm.pkg.install <pkg>`.\n"
    ) in index


def test_depth_links_follow_the_listed_states(slsdoc, tmp_path, render):
    # with clean states listed, they have a label to link to
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path,
        max_depth=1,
        target="docs/states",
        single_opts={"clean": True},
    )
    out = render(LINK_FILES, rend) / "states"
    page = (out / "settings" / "a.rst").read_text()
    assert (
        "not listed: `frm.settings.a.clean`_ and\n:ref:`frm.clean <frm.clean>`." in page
    )
    assert (
        "Removes it after :ref:`frm.services <frm.services>`.\n"
        in (out / "pkg.rst").read_text()
    )


def test_depth_links_without_labels_point_to_pages(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path,
        max_depth=1,
        target="docs/states",
        single_opts={"label_states": False},
    )
    out = render(LINK_FILES, rend) / "states"
    page = (out / "settings" / "a.rst").read_text()
    assert ".. _" not in page
    assert (
        "Other page: :doc:`frm.settings.b.y <b>`, in an index: "
        ":doc:`frm.settings.timezone <index>`,\n"
        "a directory: :doc:`frm.settings <index>`, the root: :doc:`frm <../index>`, "
        "same page: :doc:`frm.settings.a.z <a>`,\n"
    ) in page


def test_depth_links_can_be_disabled(slsdoc, tmp_path, render):
    rend = slsdoc.DepthRenderer(
        basedir=tmp_path, max_depth=1, target="docs/states", link_states=False
    )
    out = render(LINK_FILES, rend) / "states"
    for page in out.rglob("*.rst"):
        text = page.read_text()
        assert ":ref:" not in text and ":doc:" not in text
    assert "`frm.settings.b.y`_," in (out / "settings" / "a.rst").read_text()


def _roots(tmp_path, *names):
    for name in names:
        (tmp_path / name).mkdir()
        (tmp_path / name / "init.sls").write_text("test: test.nop\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "_states").mkdir()


def test_state_root_is_the_only_directory_with_init(slsdoc, tmp_path):
    _roots(tmp_path, "frm")
    assert slsdoc.find_state_root(basedir=tmp_path) == tmp_path / "frm"


def test_state_root_is_never_guessed(slsdoc, tmp_path):
    _roots(tmp_path)
    with pytest.raises(ValueError, match=r"no directory .* contains an init\.sls"):
        slsdoc.find_state_root(basedir=tmp_path)
    _roots(tmp_path / "docs", "zzz", "aaa")
    with pytest.raises(ValueError, match=r"several directories .*: aaa, zzz\. Set"):
        slsdoc.find_state_root(basedir=tmp_path / "docs")


def test_state_root_can_be_configured(slsdoc, tmp_path):
    _roots(tmp_path, "frm", "other")
    assert slsdoc.find_state_root("other", basedir=tmp_path) == tmp_path / "other"
    # it does not need an init.sls
    assert slsdoc.find_state_root("docs", basedir=tmp_path) == tmp_path / "docs"
    with pytest.raises(ValueError, match="'missing' is not a directory"):
        slsdoc.find_state_root("missing", basedir=tmp_path)


def _run_script(slsdoc, tmp_path, config=""):
    (tmp_path / "bin").mkdir()
    script = tmp_path / "bin" / "slsdoc"
    script.write_text(slsdoc.Path(slsdoc.__file__).read_text())
    (tmp_path / "pyproject.toml").write_text(config)
    return subprocess.run(
        [sys.executable, str(script)], capture_output=True, text=True, check=False
    )


def test_script_refuses_to_guess_the_state_root(slsdoc, tmp_path):
    _roots(tmp_path, "frm", "other")
    res = _run_script(slsdoc, tmp_path)
    assert res.returncode == 1
    assert res.stderr.startswith("slsdoc: Could not decide on the state root")
    assert "frm, other" in res.stderr and "Traceback" not in res.stderr
    assert not (tmp_path / "docs" / "ref").exists()


def test_script_uses_the_configured_state_root(slsdoc, tmp_path):
    _roots(tmp_path, "frm", "other")
    (tmp_path / "other" / "x.sls").write_text("{#-\n    Does x.\n#}\ntest: test.nop\n")
    res = _run_script(slsdoc, tmp_path, '[tool.slsdoc]\nroot = "other"\n')
    assert res.returncode == 0, res.stderr
    out = (tmp_path / "docs" / "ref" / "states.rst").read_text()
    assert "\nother.x\n-------\nDoes x.\n" in out and "frm" not in out
