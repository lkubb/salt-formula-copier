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
