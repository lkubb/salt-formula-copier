import textwrap

import pytest


def expect(text):
    return textwrap.dedent(text).strip("\n")


def test_remove_paths_prefix(formula):
    data = {
        "lookup": {
            "pkg": {"manager": "yum", "repos": {"stable": {}}},
            "rootgroup": "root",
        }
    }
    # relative paths apply to the wrapped subtree; parents prune when emptied
    assert formula.remove_paths(data, ["pkg"], prefix="lookup") == {
        "lookup": {"rootgroup": "root"}
    }
    assert formula.remove_paths(data, ["pkg:repos"], prefix="lookup") == {
        "lookup": {"pkg": {"manager": "yum"}, "rootgroup": "root"}
    }
    assert formula.remove_paths(data, ["pkg", "rootgroup"], prefix="lookup") == {}


def test_plain_descriptions_regression(formula):
    """
    Pins pre-existing behavior: desc comments, extra_comment_indent,
    empty-value dumps.
    """
    settings = {"install": {"pkg": "name", "flags": []}, "empty": {}}
    descs = {
        "install": {"desc": "Installation settings."},
        "install:pkg": {"desc": "The package."},
    }
    out = formula.yaml_with_descriptions(settings, descs, extra_comment_indent=2)
    assert out == expect(
        """
          # Installation settings.
        install:
            # The package.
          pkg: name
          flags: []
        empty: {}
        """
    )


def test_single_line_desc_wraps(formula):
    settings = {"a": 1}
    descs = {"a": {"desc": "word " * 20, "width": 30}}
    out = formula.yaml_with_descriptions(settings, descs)
    lines = out.splitlines()
    assert lines[-1] == "a: 1"
    assert len(lines) > 3
    assert all(line.startswith("# ") and len(line) <= 32 for line in lines[:-1])


def test_multiline_desc_verbatim(formula):
    settings = {"a": 1}
    descs = {"a": {"desc": "line1\n\nline2 with  spacing " + "x" * 100}}
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        # line1
        #
        # line2 with  spacing """
        + "x" * 100
        + """
        a: 1
        """
    )


def test_wholesale_list_matches_dump(formula):
    """
    Lists without inner descriptions must render byte-identically to a
    plain dump (output stability for untouched consumers).
    """
    settings = {"config_d": {"ignore": ["osf", "osf/pf.os"], "clean": True}}
    out = formula.yaml_with_descriptions(settings, {})
    assert out == formula.dump_yaml(settings)


def test_example_under_empty_mapping(formula):
    """
    Byte-compatible with the old `example` rendering under empty values.
    """
    settings = {"config": {"vars": {}}}
    descs = {
        "config:vars": {
            "desc": "Global variables.",
            "examples": [{"value": {"foo": "bar", "baz": ["a"]}}],
        }
    }
    out = formula.yaml_with_descriptions(settings, descs, extra_comment_indent=2)
    assert out == expect(
        """
        config:
            # Global variables.
          vars: {}
            # foo: bar
            # baz:
            #   - a
        """
    )


def test_example_under_nonempty_value(formula):
    """
    The old empty-value gating is lifted: examples render below any value.
    """
    settings = {"opts": {"real": True}}
    descs = {"opts": {"examples": [{"desc": "Alternative.", "value": {"other": 1}}]}}
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        opts:
          real: true
          # Alternative.
          # other: 1
        """
    )


def test_example_under_scalar_and_list(formula):
    settings = {"mode": "simple", "items": ["a"]}
    descs = {
        "mode": {"examples": [{"value": "advanced"}]},
        "items": {"examples": [{"value": ["b", "c"]}]},
    }
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        mode: simple
          # advanced
        items:
          - a
          # - b
          # - c
        """
    )


def test_example_header_footer(formula):
    settings = {"tables": {}}
    descs = {
        "tables": {
            "examples": [
                {
                    "value": {"t": 1},
                    "header": ["### Possible configuration"],
                    "footer": "###",
                }
            ]
        }
    }
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        tables: {}
        ### Possible configuration
          # t: 1
        ###
        """
    )


def test_multiple_examples_with_descs(formula):
    settings = {"cfg": {}}
    descs = {
        "cfg": {
            "examples": [
                {"desc": "Variant A.", "value": {"mode": "simple"}},
                {"desc": "Variant B.", "value": {"mode": "advanced"}},
            ]
        }
    }
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        cfg: {}
          # Variant A.
          # mode: simple
          # Variant B.
          # mode: advanced
        """
    )


def test_example_invalid_entries(formula):
    settings = {"a": {}}
    with pytest.raises(TypeError, match="examples.*at 'a'"):
        formula.yaml_with_descriptions(settings, {"a": {"examples": {"x": 1}}})
    with pytest.raises(TypeError, match="Invalid examples entry at 'a'"):
        formula.yaml_with_descriptions(
            settings, {"a": {"examples": [{"desc": "no value"}]}}
        )


def test_example_global_paths_resolve_inside(formula):
    """
    Global flat paths keep matching inside example values at the setting's
    path (old extra_config behavior) - including keys with spaces.
    """
    settings = {"tables": {}}
    descs = {
        "tables": {
            "examples": [
                {
                    "value": {
                        "my_table": {
                            "family": "inet",
                            "rules": {"015 state management": "x"},
                        }
                    }
                }
            ]
        },
        "tables:my_table:family": {"desc": "The family."},
        "tables:my_table:rules:015 state management": {"desc": "Rule group."},
    }
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        tables: {}
          # my_table:
          #   # The family.
          #   family: inet
          #   rules:
          #     # Rule group.
          #     015 state management: x
        """
    )


def test_entry_descriptions_beat_type_beat_global(formula):
    settings = {"cfg": {}}
    types = {"t": {"mode": {"desc": "From type."}}}
    descs = {
        "cfg": {
            "sub": "t",
            "examples": [
                {
                    "value": {"x": {"mode": 1}},
                    "descriptions": {"x:mode": {"desc": "From entry."}},
                }
            ],
        },
        "cfg:x:mode": {"desc": "From global."},
    }
    out = formula.yaml_with_descriptions(settings, descs, types=types)
    assert "From entry." in out
    assert "From type." not in out
    assert "From global." not in out

    del descs["cfg"]["examples"][0]["descriptions"]
    out = formula.yaml_with_descriptions(settings, descs, types=types)
    assert "From type." in out
    assert "From global." not in out


def test_type_on_mapping_children(formula):
    settings = {"devices": {"weird:key": {"vol": 1}}}
    descs = {"devices": {"sub": "device"}}
    types = {"device": {"": {"desc": "A device."}, "vol": {"desc": "Volume."}}}
    out = formula.yaml_with_descriptions(settings, descs, types=types)
    assert out == expect(
        """
        devices:
          # A device.
          weird:key:
            # Volume.
            vol: 1
        """
    )


def test_nested_types(formula):
    settings = {"tables": {"t1": {"chains": {"c1": {"hook": "input"}}}}}
    descs = {"tables": {"sub": "table"}}
    types = {
        "table": {"chains": {"desc": "Chains.", "sub": "chain"}},
        "chain": {"hook": {"desc": "The hook."}},
    }
    out = formula.yaml_with_descriptions(settings, descs, types=types)
    assert out == expect(
        """
        tables:
          t1:
            # Chains.
            chains:
              c1:
                # The hook.
                hook: input
        """
    )


def test_type_on_list_items(formula):
    settings = {"accounts": [{"addr": "a@b", "type": "imap"}]}
    descs = {"accounts": {"desc": "Accounts.", "sub": "account"}}
    types = {
        "account": {"": {"desc": "An account."}, "addr": {"desc": "Mail address."}}
    }
    out = formula.yaml_with_descriptions(settings, descs, types=types)
    # the first key carries the "- " marker, so its desc renders above it
    assert out == expect(
        """
        # Accounts.
        accounts:
          # An account.
            # Mail address.
          - addr: a@b
            type: imap
        """
    )


def test_type_on_list_items_inner_desc(formula):
    settings = {"accounts": [{"type": "imap", "addr": "a@b"}]}
    descs = {"accounts": {"sub": "account"}}
    types = {"account": {"addr": {"desc": "Mail address."}}}
    out = formula.yaml_with_descriptions(settings, descs, types=types)
    assert out == expect(
        """
        accounts:
          - type: imap
            # Mail address.
            addr: a@b
        """
    )


def test_unknown_type_raises(formula):
    settings = {"cfg": {"a": 1}}
    with pytest.raises(ValueError, match="Unknown settings type 'nope'"):
        formula.yaml_with_descriptions(settings, {"cfg": {"sub": "nope"}})


def test_sub_must_be_str(formula):
    settings = {"cfg": {"a": 1}}
    with pytest.raises(TypeError, match="'sub' at 'cfg'"):
        formula.yaml_with_descriptions(settings, {"cfg": {"sub": {"inline": {}}}})


def test_index_paths_itemwise(formula):
    """
    Heterogeneous lists (macos dock tiles shape) with per-index paths.
    """
    settings = {
        "tiles": {"apps": ["/App.app", None, {"label": "FF", "path": "/F.app"}]}
    }
    descs = {
        "tiles:apps:0": {"desc": "First."},
        "tiles:apps:2:path": {"desc": "The path."},
    }
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        tiles:
          apps:
            # First.
            - /App.app
            - null
            - label: FF
              # The path.
              path: /F.app
        """
    )


def test_index_path_out_of_range_ignored(formula):
    settings = {"l": [1, 2]}
    out = formula.yaml_with_descriptions(settings, {"l:5": {"desc": "x"}})
    assert out == expect(
        """
        l:
          - 1
          - 2
        """
    )


def test_multiline_string_list_item(formula):
    settings = {"l": ["line1\nline2"]}
    descs = {"l:0": {"desc": "Multi."}}
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        l:
          # Multi.
          - |-
            line1
            line2
        """
    )


def test_item_examples(formula):
    settings = {"l": [{"a": 1}]}
    descs = {"l:0": {"examples": [{"value": {"b": 2}}]}}
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        l:
          - a: 1
            # b: 2
        """
    )


def test_example_itemwise_list_value(formula):
    settings = {"cfg": {}}
    descs = {
        "cfg": {"examples": [{"value": [{"x": 1}, "scalar"]}]},
        "cfg:0:x": {"desc": "X."},
    }
    out = formula.yaml_with_descriptions(settings, descs)
    assert out == expect(
        """
        cfg: {}
          #   # X.
          # - x: 1
          # - scalar
        """
    )


def test_runaway_example_nesting_guard(formula):
    settings = {"root": {"a": {}}}
    descs = {"root": {"sub": "rec"}}
    types = {"rec": {"": {"sub": "rec", "examples": [{"value": {"child": {}}}]}}}
    with pytest.raises(RuntimeError, match="Runaway example nesting"):
        formula.yaml_with_descriptions(settings, descs, types=types)


def test_indent_guard(formula):
    with pytest.raises(ValueError, match="indent=2"):
        formula.yaml_with_descriptions({"a": 1}, {}, indent=4)


def test_self_referential_type_terminates(formula):
    settings = {"menu": {"entry": {"sub_entries": {"nested": {}}}}}
    descs = {"menu": {"sub": "entry"}}
    types = {
        "entry": {
            "": {"desc": "An entry."},
            "sub_entries": {"desc": "Children.", "sub": "entry"},
        }
    }
    out = formula.yaml_with_descriptions(settings, descs, types=types)
    assert out.count("# An entry.") == 2
    assert "# Children." in out


def test_mapping_keys_are_yaml_quoted(formula):
    """
    Mapping keys must round-trip through the dumper: reserved scalars like
    `*` (SSH `Host *` in tool-ssh), booleans and numbers would otherwise
    render unquoted and break the output's YAML validity.
    """
    import yaml

    settings = {
        "config": {
            "Hosts": {
                "*": {"ForwardAgent": False},
                "yes": {"Port": 22},
                5: {"User": "u"},
            },
        },
    }
    # desc inside forces keywise rendering of the mapping
    descs = {"config:Hosts:*:ForwardAgent": {"desc": "No agent forwarding."}}
    out = formula.yaml_with_descriptions(settings, descs, extra_comment_indent=2)
    parsed = yaml.safe_load(out)
    assert parsed["config"]["Hosts"]["*"] == {"ForwardAgent": False}
    assert parsed["config"]["Hosts"]["yes"] == {"Port": 22}
    assert parsed["config"]["Hosts"][5] == {"User": "u"}
    assert "'*':" in out


def test_long_and_multiline_mapping_keys_stay_on_one_line(formula):
    """
    Keys are written in front of a colon, so the dumper must neither fold
    long ones (default width is 80) nor use block style for multiline ones.
    """
    import yaml

    long_key = " ".join(["word"] * 40)
    multiline_key = "first\nsecond"
    settings = {"config": {long_key: {"a": 1}, multiline_key: {"b": 2}, "plain": 3}}
    # desc inside forces keywise rendering of the mapping
    descs = {
        f"config:{long_key}:a": {"desc": "Long."},
        f"config:{multiline_key}:b": {"desc": "Multi."},
    }
    out = formula.yaml_with_descriptions(settings, descs)
    assert f"  {long_key}:\n" in out
    assert "# Long." in out
    assert "# Multi." in out
    assert yaml.safe_load(out) == settings
