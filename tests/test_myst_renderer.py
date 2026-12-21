def test_basic_headings_and_descs(formula):
    settings = {"install": {"pkg": "name"}}
    descs = {
        "install": {"desc": "Installation settings."},
        "install:pkg": {"desc": "The package."},
    }
    out = formula.myst_with_descriptions(settings, descs)
    assert ":::{conf} install" in out
    assert "## `install`" in out
    assert "Installation settings." in out
    assert ":::{conf} install:pkg" in out
    assert "### `pkg`" in out
    assert "The package." in out


def test_conf_css_class_directive(formula):
    # regression: a lost f-string prefix emitted literal doubled braces,
    # which MyST reports as an unknown directive
    out = formula.myst_with_descriptions(
        {"install": {"pkg": "name"}}, {"install": {"desc": "Installation settings."}}
    )
    assert out.count(":::{cssclass} conf") == 2
    assert "{{" not in out


def test_example_fence(formula):
    settings = {"tables": {}}
    descs = {
        "tables": {
            "desc": "nftables tables to manage.",
            "examples": [
                {
                    "desc": "A minimal table.",
                    "value": {"my_table": {"family": "inet"}},
                    "header": ["### ignored in docs"],
                }
            ],
        },
        "tables:my_table:family": {"desc": "The family."},
    }
    out = formula.myst_with_descriptions(settings, descs)
    assert "nftables tables to manage." in out
    assert "A minimal table." in out
    assert "```yaml" in out
    # values plain, descriptions as comments inside the fence
    assert "my_table:" in out
    assert "    # The family." in out
    assert "  family: inet" in out
    assert "### ignored in docs" not in out
    # previously, extra_config/example content was invisible to the docs
    assert out.index("```yaml") > out.index("A minimal table.")


def test_example_fence_in_dlist(formula):
    settings = {"cfg": {}}
    descs = {"cfg": {"examples": [{"value": {"x": 1}}]}}
    out = formula.myst_with_descriptions(settings, descs, dlist_breakpoint=2)
    # dlist terms need content: desc falls back, fence indented to content col
    assert "`cfg`" in out
    assert ":   (no description)" in out
    assert "    ```yaml" in out
    assert "    x: 1" in out


def test_list_items_documented(formula):
    settings = {"accounts": [{"addr": "a@b"}]}
    descs = {"accounts": {"sub": "account"}}
    types = {
        "account": {"": {"desc": "An account."}, "addr": {"desc": "Mail address."}}
    }
    out = formula.myst_with_descriptions(settings, descs, types=types)
    assert ":::{conf} accounts:0" in out
    assert "### `0`" in out
    assert "An account." in out
    assert ":::{conf} accounts:0:addr" in out
    assert "#### `addr`" in out
    assert "Mail address." in out


def test_list_items_documented_only(formula):
    """
    Undescribed sample list items and their undocumented inner keys must
    not clutter the docs with bare numeric headings or stubs.
    """
    settings = {
        "apps": [
            "/App.app",
            {"label": "FF", "path": "/F.app"},
            {"label": "Sub"},
        ]
    }
    descs = {
        "apps:1:path": {"desc": "The app path."},
    }
    out = formula.myst_with_descriptions(settings, descs)
    # item 1 renders only because a descendant is documented
    assert "### `1`" in out
    assert "#### `path`" in out
    assert "The app path." in out
    # undescribed sibling item/keys are skipped entirely
    assert "### `0`" not in out
    assert "### `2`" not in out
    assert "#### `label`" not in out
    assert "(no description)" not in out


def test_list_items_documented_only_dlist(formula):
    settings = {"apps": [{"label": "FF", "path": "/F.app"}]}
    descs = {"apps:0:path": {"desc": "The app path."}}
    out = formula.myst_with_descriptions(settings, descs, dlist_breakpoint=2)
    # container item needs dlist content -> structural filler stays
    assert "`0`" in out
    assert ":   (no description)" in out
    assert "The app path." in out
    assert "`label`" not in out


def test_undescribed_mapping_keys_still_documented(formula):
    # outside lists, the document-everything behavior is unchanged
    settings = {"cfg": {"plain": 1}}
    out = formula.myst_with_descriptions(settings, {"cfg": {"desc": "Config."}})
    assert "### `plain`" in out


def test_wholesale_list_stays_invisible(formula):
    settings = {"ignore": ["osf"]}
    out = formula.myst_with_descriptions(settings, {"ignore": {"desc": "Patterns."}})
    assert "## `ignore`" in out
    assert "Patterns." in out
    assert "`0`" not in out


def test_myst_priority_and_dlist_maxdepth_unchanged(formula):
    settings = {"a": {"b": {"c": 1}}}
    descs = {
        "a": {"desc": "plain", "docs": "docs-text", "myst": "myst-text"},
        "a:b": {"maxdepth": 0},
    }
    out = formula.myst_with_descriptions(settings, descs)
    assert "myst-text" in out
    assert "docs-text" not in out
    assert "`c`" not in out


def test_null_descriptions_are_treated_as_empty(formula):
    # the YAML renderer tolerates `desc: null`, the docs must not crash on it
    settings = {"a": 1, "b": 2, "c": 3}
    descs = {
        "a": {"desc": None},
        "b": {"desc": "plain", "myst": None},
        "c": {"docs": None, "desc": "plain"},
    }
    out = formula.myst_with_descriptions(settings, descs)
    assert "## `a`" in out
    # as with an empty string, a present higher-priority field wins
    assert "plain" not in out
    assert formula.yaml_with_descriptions(settings, descs).count("# plain") == 2
