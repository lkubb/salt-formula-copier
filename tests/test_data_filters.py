import jinja2
import pytest
import yaml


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


@pytest.mark.parametrize(
    "value",
    [
        "{{ grains.os }}",
        "{{ salt['grains.get']('os') }}",
        "/opt/{{ grains.id }}/data",
        "{% if x %}a{% endif %}",
        "x:{{ port }}",
        "{{ a }}#{{ b }}",
    ],
)
def test_plain_jinja_dumps_verbatim(formula, value):
    assert formula.dump_yaml({"key": value}, plain_jinja=True) == f"key: {value}"


@pytest.mark.parametrize(
    "value",
    [
        "{{ x }} # not a comment",
        "# {{ x }}",
        "{{ a }}: {{ b }}",
        "{{ a }}:",
        "- {{ dash }}",
        "? {{ key }}",
        "{{ salt['a']('b') }} # \"both\" quote 'styles'",
    ],
)
def test_plain_jinja_keeps_ambiguous_strings_intact(formula, value):
    # literal YAML indicators around the Jinja must not truncate/restructure
    # the value, and no quote escaping may touch the Jinja itself
    out = formula.dump_yaml({"key": value, "items": [value]}, plain_jinja=True)
    assert value in out
    assert yaml.safe_load(out) == {"key": value, "items": [value]}


@pytest.mark.parametrize(
    "data,expected",
    [
        ({"a": "{{ x }}"}, True),
        ({"a": ["b", {"c": "{% if x %}"}]}, True),
        ({"a": "multi\n{# comment #}\nline"}, True),
        ({"{{ key }}": 1}, True),
        ({"a": "echo ${#arr[@]}"}, False),
        ({"a": "{{ unclosed", "b": "100 {% done"}, False),
        ({"a": 1, "b": None, "c": [True, 2.5]}, False),
    ],
)
def test_has_jinja(formula, data, expected):
    assert formula.has_jinja(data) is expected


@pytest.mark.parametrize(
    "value",
    [
        "echo ${#arr[@]}",
        "{# starts with it",
        "it's 100 {% of \"both\" quote 'styles'",
        "unicode \u00e9 {{ unclosed",
        "trailing newline {#\n",
        "multi\nline {# string\n",
        "multi\n{{{ line with 'quotes' {%\nand trailing space \n",
    ],
)
@pytest.mark.parametrize("trim_blocks", [False, True])
def test_lone_jinja_marker_survives_template_rendering(formula, value, trim_blocks):
    # in a template, a lone opening marker would start an unclosed construct
    # (the value is not placed last since the dump is stripped as a whole)
    data = {"cmd": value, "items": [value], "real": "{{ grains.os }}"}
    out = formula.dump_yaml(data, plain_jinja=True)
    env = jinja2.Environment(trim_blocks=trim_blocks, lstrip_blocks=trim_blocks)
    rendered = env.from_string(out).render(grains={"os": "Debian"})
    assert yaml.safe_load(rendered) == {**data, "real": "Debian"}


def test_lone_jinja_marker_is_untouched_outside_templates(formula):
    data = {"cmd": "echo ${#arr[@]}"}
    assert formula.has_jinja(data) is False
    assert formula.dump_yaml(data) == "cmd: echo ${#arr[@]}"
