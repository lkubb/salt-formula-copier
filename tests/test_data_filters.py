import jinja2
import pytest


def test_flatten_dict_stringifies_keys(formula):
    # YAML answers can carry non-string keys, which used to crash the join
    data = {"ports": {80: "http", True: "yes", None: "null"}, "a": {"b": 1}}
    assert formula.flatten_dict(data, include_intermediates=True) == {
        "ports": None,
        "ports:80": "http",
        "ports:True": "yes",
        "ports:None": "null",
        "a": None,
        "a:b": 1,
    }


def test_flatten_dict_paths_match_description_lookup(formula):
    # the flattened path of a non-string key is the one the renderer resolves
    settings = {"ports": {80: "http"}}
    (path,) = (
        key for key, val in formula.flatten_dict(settings).items() if val == "http"
    )
    out = formula.yaml_with_descriptions(settings, {path: {"desc": "The HTTP port."}})
    assert "# The HTTP port." in out


@pytest.mark.parametrize(
    "parts,expected",
    [
        (["x", "lookup", "paths", "config_db"], "x.lookup.paths.config_db"),
        (
            ["x", "lookup", "paths", "config_gitea-db"],
            'x.lookup.paths["config_gitea-db"]',
        ),
        (["x", "my-sub", "config"], 'x["my-sub"].config'),
        (["x", "ports", 80], "x.ports[80]"),
        (["x", "ports", "80"], 'x.ports["80"]'),
        (["x", "flags", True], "x.flags[true]"),
        (["x", 'we"ird\\'], 'x["we\\"ird\\\\"]'),
        (["x"], "x"),
    ],
)
def test_jinja_ref(formula, parts, expected):
    assert formula.jinja_ref(parts) == expected


def test_jinja_ref_resolves_at_runtime(formula):
    data = {"lookup": {"paths": {"config_gitea-db": "db.env"}}, "ports": {80: "http"}}
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    for parts, expected in (
        (["x", "lookup", "paths", "config_gitea-db"], "db.env"),
        (["x", "ports", 80], "http"),
    ):
        tpl = env.from_string("{{ " + formula.jinja_ref(parts) + " }}")
        assert tpl.render(x=data) == expected


def test_merge_descriptions_keeps_default_desc_for_empty_stub(formula):
    defaults = {"install:rootless": {"desc": "Install rootless containers."}}
    # the auto-generated answer stub for an overridden flavor default
    overrides = {"install:rootless": {"desc": ""}, "custom": {"desc": ""}}
    assert formula.merge_descriptions(defaults, overrides) == {
        "install:rootless": {"desc": "Install rootless containers."},
        "custom": {"desc": ""},
    }
    # inputs stay untouched
    assert overrides["install:rootless"] == {"desc": ""}


def test_merge_descriptions_otherwise_merges_like_merge(formula):
    defaults = {
        "a": {"desc": "Default A.", "examples": [{"value": 1}]},
        "b": {"desc": "Default B."},
    }
    overrides = {
        "a": {"desc": "Custom A."},
        "b": {"desc": None, "examples": [{"value": 2}]},
        "c": {"desc": "New."},
    }
    assert formula.merge_descriptions(defaults, overrides) == {
        "a": {"desc": "Custom A.", "examples": [{"value": 1}]},
        "b": {"desc": "Default B.", "examples": [{"value": 2}]},
        "c": {"desc": "New."},
    }
    assert formula.merge_descriptions(defaults, {}) == defaults
