import copy
import re
import textwrap
from collections import namedtuple
from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml
from jinja2.ext import Extension


def represent_str(dumper, data):
    """
    Represent multiline strings using "|"
    """
    if len(data.splitlines()) > 1:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


class OpinionatedYamlDumper(yaml.SafeDumper):
    """
    Indent lists by two spaces
    """

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow=flow, indentless=False)


class _LiteralStr(str):
    """
    A string that is always dumped as a literal block scalar.
    """


def represent_literal_str(dumper, data):
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(data), style="|")


OpinionatedYamlDumper.add_representer(str, represent_str)
OpinionatedYamlDumper.add_representer(_LiteralStr, represent_literal_str)


VERSIONS_FILE = Path(__file__).parent.parent / "data" / "versions.yaml"


def load_versions(path=VERSIONS_FILE):
    """
    Load the centrally managed tool versions.

    Hooks are pinned as ``<commit>  # <version>``, exactly what is
    rendered into the hook configuration. Use the ``version`` filter
    to get the plain version of such an entry.
    """
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def plain_version(pin):
    """
    Return the version of a pin, i.e. the comment of ``<commit>  # <version>``
    without a leading ``v``. A plain version is returned as is.
    """
    version = str(pin).rsplit("#", maxsplit=1)[-1].strip()
    return version[1:] if re.match(r"v\d", version) else version


class ToolVersions(Extension):
    """
    Provide the contents of data/versions.yaml as ``versions`` in all templates.
    """

    def __init__(self, environment):
        super().__init__(environment)
        environment.globals["versions"] = load_versions()
        environment.filters["version"] = plain_version


class YamlDumper(Extension):
    def __init__(self, environment):
        super().__init__(environment)
        environment.filters["yaml"] = dump_yaml
        environment.filters["to_flow_yaml"] = to_flow_yaml


def to_flow_yaml(data):
    """
    Serialize data as compact flow-style YAML, e.g. to pass it from one
    (computed) answer to the next. Unlike JSON, this keeps mapping keys
    that are not strings (``80: http``).
    """
    return yaml.safe_dump(
        data, default_flow_style=True, width=float("inf"), sort_keys=False
    ).strip()


def dump_yaml(data, flow_style=False, indent=0, sort_keys=False, plain_jinja=False):
    """
    Dump data as YAML.

    plain_jinja
        The output is going to be rendered as a (Salt runtime) Jinja template:
        Jinja in string values is preserved verbatim instead of being quoted,
        see ``_extract_jinja_scalars``. Only set this when the target file
        really is a template.
    """
    jinja_scalars = {}
    if plain_jinja:
        data = _extract_jinja_scalars(data, jinja_scalars)
    ret = yaml.dump(
        data,
        Dumper=OpinionatedYamlDumper,
        indent=indent,
        default_flow_style=flow_style,
        canonical=False,
        sort_keys=sort_keys,
    )
    if ret.endswith("...\n") and (ret == "...\n" or ret[-5] == "\n"):
        # only strip the document-end marker when it is a standalone line,
        # not an ellipsis that is part of the final value
        ret = ret.removesuffix("...\n")
    ret = ret.strip()
    for token, orig in jinja_scalars.items():
        ret = ret.replace(token, orig)
    return ret


_JINJA_OPENER = re.compile(r"\{[{%#]")
# A complete Jinja expression/statement/comment. A lone opening marker does
# not make a string Jinja, e.g. the shell syntax ``${#arr[@]}`` contains ``{#``.
_JINJA_CONSTRUCT = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.DOTALL)
# YAML indicators in the literal parts of a Jinja-bearing string that would
# change its meaning when dumped unquoted: a comment start, a mapping value
# indicator or a leading block sequence/complex key indicator.
_PLAIN_HAZARD = re.compile(r"(^|\s)#|:(\s|$)|^[-?](\s|$)")


def has_jinja(data):
    """
    Whether any string inside (nested) data, including mapping keys,
    contains a complete (Salt runtime) Jinja construct.
    """
    if isinstance(data, str):
        return bool(_JINJA_CONSTRUCT.search(data))
    if isinstance(data, Mapping):
        return any(has_jinja(key) or has_jinja(val) for key, val in data.items())
    if isinstance(data, Sequence):
        return any(has_jinja(val) for val in data)
    return False


def _extract_jinja_scalars(data, store):
    """
    Replace single-line string values bearing (Salt runtime) Jinja syntax
    with plain-safe placeholder tokens, which are substituted back verbatim
    after dumping. This avoids PyYAML quoting them (which would force the
    rendered result into a string) and corrupting embedded single quotes
    via ``''``-doubling. Multiline strings keep their block style, which
    already preserves Jinja verbatim.

    When the text around the Jinja would be read as YAML syntax if left
    unquoted (``{{ x }} # no comment``, ``{{ a }}: b``, ``- {{ c }}``), the
    string is dumped as a literal block scalar instead. That keeps it a
    string without any quote escaping that could break the Jinja.

    Strings without Jinja that contain a lone opening marker (``${#arr[@]}``)
    are escaped, since the dump is rendered as a template.
    """
    if isinstance(data, str):
        if not _JINJA_CONSTRUCT.search(data):
            if not _JINJA_OPENER.search(data):
                return data
            if data.splitlines() != [data]:
                # With line breaks: force a block scalar (the dumper falls back
                # to double quotes), neither of which escapes single quotes.
                # No block tags (trim_blocks would eat line breaks) and no
                # spaces (the dumper could fold there).
                return _LiteralStr(
                    _JINJA_OPENER.sub(lambda mrk: f"{{{{'{mrk.group()}'}}}}", data)
                )
            # Never dumped as a plain scalar because of the leading brace.
            # Any quote escaping passes through the raw block unchanged.
            return f"{{% raw %}}{data}{{% endraw %}}"
        if len(data.splitlines()) == 1:
            if _PLAIN_HAZARD.search(_JINJA_CONSTRUCT.sub("J", data)):
                return _LiteralStr(data)
            token = f"ZZPLAINJINJAZZ{len(store)}ZZ"
            store[token] = data
            return token
        return data
    if isinstance(data, Mapping):
        return {key: _extract_jinja_scalars(val, store) for key, val in data.items()}
    if isinstance(data, Sequence):
        return [_extract_jinja_scalars(val, store) for val in data]
    return data


class RecursiveData(Extension):
    def __init__(self, environment):
        super().__init__(environment)
        environment.filters["merge"] = merge
        environment.filters["merge_descriptions"] = merge_descriptions
        environment.filters["jinja_ref"] = jinja_ref
        environment.filters["remove_paths"] = remove_paths
        environment.filters["traverse"] = traverse
        environment.filters["flatten_dict"] = flatten_dict
        environment.filters["has_jinja"] = has_jinja
        environment.filters["yaml_with_descriptions"] = yaml_with_descriptions
        environment.filters["myst_with_descriptions"] = myst_with_descriptions


def merge(base, *dicts, merge_lists=False):
    """
    Merge two or more dictionaries recursively.
    Does not modify in-place.
    """
    res = copy.deepcopy(base)
    for single in dicts:
        update(res, copy.deepcopy(single), merge_lists=merge_lists)
    return res


def merge_descriptions(base, overrides):
    """
    Merge flat description mappings like ``merge``, with one exception:
    an empty ``desc`` in ``overrides`` does not blank a ``desc`` found in ``base``.

    The auto-generated ``*_descriptions`` answer stubs carry ``desc: ''`` for
    every path in the corresponding settings answer. Without this, overriding
    the value of a flavor default would silently erase its description.
    """
    res = merge(base, overrides)
    for path, meta in base.items():
        merged = res.get(path)
        if (
            isinstance(meta, Mapping)
            and meta.get("desc")
            and isinstance(merged, Mapping)
            and not merged.get("desc")
        ):
            merged["desc"] = copy.deepcopy(meta["desc"])
    return res


_JINJA_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def jinja_ref(parts):
    """
    Render a Jinja expression that looks up a nested value, given the
    variable name followed by the keys leading to it.

    Keys that are valid Jinja names use attribute syntax (``a.b.c``).
    Everything else (hyphenated names, integers, ...) is subscripted
    (``a["b-c"][0]``), since ``a.b-c`` would be parsed as a subtraction.
    """
    head, *rest = parts
    res = str(head)
    for part in rest:
        if isinstance(part, str):
            if _JINJA_NAME.fullmatch(part):
                res += f".{part}"
            else:
                escaped = part.replace("\\", "\\\\").replace('"', '\\"')
                res += f'["{escaped}"]'
        else:
            # bool/None/numbers: Jinja accepts the lowercased Python repr
            res += f"[{str(part).lower()}]"
    return res


def update(dest, upd, recursive_update=True, merge_lists=False):
    """
    Recursive version of the default dict.update.

    Adapted from salt.utils.dictupdate.update.
    """
    if any(not isinstance(data, Mapping) for data in (dest, upd)):
        raise TypeError("Cannot update using non-dict types")
    updkeys = list(upd)
    if not set(dest) & set(updkeys):
        recursive_update = False
    if recursive_update:
        for key in updkeys:
            val = upd[key]
            try:
                dest_subkey = dest.get(key, None)
            except AttributeError:
                dest_subkey = None
            if all(isinstance(dval, Mapping) for dval in (dest_subkey, val)):
                ret = update(dest_subkey, val, merge_lists=merge_lists)
                dest[key] = ret
            elif isinstance(dest_subkey, list) and isinstance(val, list):
                if merge_lists:
                    merged = copy.deepcopy(dest_subkey)
                    merged.extend([x for x in val if x not in merged])
                    dest[key] = merged
                else:
                    dest[key] = upd[key]
            else:
                dest[key] = upd[key]
        return dest
    for k in upd:
        dest[k] = upd[k]
    return dest


def remove_paths(data, paths, *, delimiter=":", flat=False, prefix=None):
    """
    Remove a list of delimited paths from a mapping.
    Missing paths are ignored, mappings that become empty because of a
    removal are pruned. Does not modify in-place.

    With ``flat``, the mapping's top-level keys are treated as already
    flattened paths (like ``settings_descriptions``): keys equal to a given
    path or below it are removed.

    With ``prefix``, each path is prepended with ``<prefix><delimiter>``
    before removal - useful when the paths are relative to a subtree of
    ``data`` (e.g. ``lookup_defaults_exclude`` paths applied to a mapping
    wrapped in ``lookup:``), with the benefit that the wrapper itself is
    pruned when it ends up empty.
    """
    res = copy.deepcopy(data)
    if not isinstance(res, Mapping):
        raise TypeError("Cannot remove paths from non-dict types")
    if prefix is not None:
        paths = [f"{prefix}{delimiter}{path}" for path in paths]
    if flat:
        return {
            key: val
            for key, val in res.items()
            if not any(
                key == path or key.startswith(path + delimiter) for path in paths
            )
        }
    for path in paths:
        parts = path.split(delimiter) if isinstance(path, str) else list(path)
        if parts:
            _remove_path(res, parts)
    return res


_MISSING = object()


def _path_part(key):
    """
    How a mapping key is spelled inside a delimited path. Keys that are
    not strings are written like in YAML (``80``, ``true``, ``null``).
    """
    if isinstance(key, bool):
        return "true" if key else "false"
    if key is None:
        return "null"
    return str(key)


def _find_key(data, part):
    """
    Find the mapping key a path part refers to. Path parts are strings,
    mapping keys do not need to be (``ports:80`` addresses ``{ports: {80: x}}``).
    """
    try:
        if part in data:
            return part
    except TypeError:
        return _MISSING
    for key in data:
        if not isinstance(key, str) and _path_part(key) == part:
            return key
    return _MISSING


def _remove_path(data, parts):
    """
    Remove a single key path from a nested mapping, pruning emptied parents.
    Returns whether a key was removed.
    """
    key, *rest = parts
    if not isinstance(data, Mapping):
        return False
    key = _find_key(data, key)
    if key is _MISSING:
        return False
    if not rest:
        del data[key]
        return True
    removed = _remove_path(data[key], rest)
    if removed and isinstance(data[key], Mapping) and not data[key]:
        del data[key]
    return removed


def traverse(data, key, default=None, *, delimiter=":"):
    """
    Recursively traverse into nested dictionaries and lists.
    """
    ptr = data
    if isinstance(key, str):
        parts = key.split(delimiter)
    elif not isinstance(key, Sequence):
        parts = [key]
    else:
        parts = key

    for item in parts:
        if isinstance(ptr, Sequence):
            try:
                idx = int(item)
                ptr = ptr[idx]
            except (IndexError, TypeError, ValueError):
                return default
        else:
            if not isinstance(ptr, Mapping):
                return default
            found = _find_key(ptr, item)
            if found is _MISSING:
                return default
            ptr = ptr[found]
    return ptr


def flatten_dict(
    data,
    *,
    delimiter=":",
    ignore_keys=(),
    stop_at_keys=(),
    stop_at_parent=False,
    include_stop_key=True,
    include_intermediates=False,
    prefix=None,
):
    """
    Take in a (recursive) mapping and transform it into a 1D mapping.

    delimiter
        The string to include between distinct subdict keys. Defaults to a colon (``:``).

    ignore_keys
        A list of key names to ignore when flattening subdicts.

    stop_at_keys
        A list of key names to not flatten further.

    stop_at_parent
        Apply ``stop_at_keys`` to the parent of the key instead of the key itself.
        Defaults to false.

    include_stop_key
        When stopping flattening because a key is in ``stop_at_keys``, include its name in the flattened path.
        Defaults to true.

    include_intermediates
        Include intermediate paths (which are mappings themselves) in the return dict keys (the values are None).
        Defaults to false.

    Non-string keys are stringified in the flattened paths, consistent with
    how descriptions address them (see ``DescriptionScope.child``).
    """
    res = {}
    prefix = prefix or []
    if not isinstance(data, Mapping):
        raise TypeError("Cannot flatten non-dict")
    if isinstance(ignore_keys, str):
        ignore_keys = (ignore_keys,)
    if isinstance(stop_at_keys, str):
        stop_at_keys = (stop_at_keys,)
    for key, val in data.items():
        if key in ignore_keys:
            continue
        if (
            isinstance(val, Mapping)
            and (not stop_at_parent and key not in stop_at_keys)
            and not (stop_at_parent and any(child in stop_at_keys for child in val))
        ):
            if include_intermediates:
                res[delimiter.join([*prefix, _path_part(key)])] = None
            res.update(
                flatten_dict(
                    val,
                    prefix=[*prefix, _path_part(key)],
                    delimiter=delimiter,
                    ignore_keys=ignore_keys,
                    stop_at_keys=stop_at_keys,
                    stop_at_parent=stop_at_parent,
                    include_stop_key=include_stop_key,
                    include_intermediates=include_intermediates,
                )
            )
            continue
        if isinstance(val, (list, dict)):
            val = copy.deepcopy(val)
        res[
            delimiter.join(
                prefix
                + (
                    [_path_part(key)]
                    if include_stop_key or key not in stop_at_keys
                    else []
                )
            )
        ] = val
    return res


_YamlRenderOpts = namedtuple(
    "_YamlRenderOpts", ("indent", "extra_comment_indent", "comment_width")
)

# Maximum nesting of examples inside example values. Guards against a type
# that applies itself to its children (via ``sub``) while also carrying
# ``examples``, which would otherwise recurse forever.
_MAX_EXAMPLE_DEPTH = 5


class DescriptionScope:
    """
    Layered description lookup for a single node of a settings tree.

    A scope resolves the documentation meta mapping for the node at ``path``
    from several sources (frames), highest priority first:

    * per-example-entry ``descriptions`` overrides (``ENTRY``), innermost first
    * named types activated via ``sub`` (``TYPE``), innermost first
    * the flat descriptions mapping with absolute paths (``GLOBAL``)

    The first frame containing the node's (relative) path wins and its meta
    mapping is returned wholesale - fields are never merged across frames.

    A meta mapping can reference a named type with ``sub: <name>``: each
    direct child of the node (mapping value or list item) then resolves the
    type's relative paths, where the reserved ``''`` path describes the child
    itself. Types only activate while descending into finite data, hence
    self-referential types are legal and terminate naturally.

    Meta mappings are open: unknown keys are ignored, which allows carrying
    additional metadata (e.g. future validation hints) without breaking
    rendering.
    """

    GLOBAL, TYPE, ENTRY = 0, 1, 2

    __slots__ = ("_meta", "delimiter", "example_depth", "frames", "path", "types")

    def __init__(self, descriptions, types=None, *, delimiter=":"):
        self.delimiter = delimiter
        self.types = types or {}
        self.path = ()
        self.example_depth = 0
        # (priority class, push sequence, meta mapping, path relative to the mapping's root)
        self.frames = [(self.GLOBAL, 0, descriptions or {}, ())]
        self._meta = None

    @property
    def render_path(self):
        return self.delimiter.join(self.path)

    def _spawn(self, path, frames, example_depth=None):
        new = object.__new__(type(self))
        new.delimiter = self.delimiter
        new.types = self.types
        new.path = path
        new.frames = frames
        new.example_depth = (
            self.example_depth if example_depth is None else example_depth
        )
        new._meta = None
        return new

    def child(self, key):
        """
        Descend into a mapping key or list index.
        """
        key = _path_part(key)
        frames = [
            (prio, seq, mapping, rel + (key,))
            for prio, seq, mapping, rel in self.frames
        ]
        if (sub := self.meta().get("sub")) is not None:
            if not isinstance(sub, str):
                raise TypeError(
                    f"'sub' at '{self.render_path}' must be a string naming a settings type"
                )
            try:
                typedef = self.types[sub]
            except KeyError:
                raise ValueError(
                    f"Unknown settings type '{sub}' referenced at '{self.render_path}'"
                ) from None
            if not isinstance(typedef, Mapping):
                raise TypeError(f"Settings type '{sub}' must be a mapping")
            frames.append((self.TYPE, len(frames), typedef, ()))
        return self._spawn(self.path + (key,), frames)

    def with_entry_descriptions(self, descriptions):
        """
        Derive a scope for an example entry's value, rooted at the current
        node, optionally with per-entry description overrides.
        """
        example_depth = self.example_depth + 1
        if not descriptions:
            return self._spawn(self.path, list(self.frames), example_depth)
        if not isinstance(descriptions, Mapping):
            raise TypeError(
                f"Example 'descriptions' at '{self.render_path}' must be a mapping"
            )
        frames = self.frames + [(self.ENTRY, len(self.frames), descriptions, ())]
        return self._spawn(self.path, frames, example_depth)

    def meta(self):
        """
        Resolve the documentation meta mapping for the current node.
        Returns an empty mapping when nothing documents it.
        """
        if self._meta is None:
            resolved = {}
            for prio, _, mapping, rel in sorted(
                self.frames, key=lambda frame: frame[:2], reverse=True
            ):
                if prio == self.GLOBAL and not rel:
                    continue
                if (lookup := self.delimiter.join(rel)) in mapping:
                    resolved = mapping[lookup]
                    if not isinstance(resolved, Mapping):
                        raise TypeError(
                            f"Wrong meta description at '{self.render_path}'"
                        )
                    break
            self._meta = resolved
        return self._meta

    def targets_within(self):
        """
        Whether any frame documents a path strictly below the current node.
        Used to decide between itemwise and wholesale list rendering.
        """
        for _, _, mapping, rel in self.frames:
            base = self.delimiter.join(rel)
            prefix = base + self.delimiter if base else ""
            if any(key and key != base and key.startswith(prefix) for key in mapping):
                return True
        return False


def yaml_with_descriptions(
    settings,
    descriptions,
    *,
    types=None,
    delimiter=":",
    indent=2,
    extra_comment_indent=0,
    comment_width=70,
):
    """
    Renders ``pillar.example`` files.

    settings
        The formula configuration.

    descriptions
        A mapping of formula settings to doc configuration. Unlike the nested
        ``settings`` dict, keys must be flattened
        (``{foo: {bar: {baz: false}}}`` => ``{foo:bar:baz: {}}``).
        List items can be addressed via their index
        (``{foo: [{bar: false}]}`` => ``{foo:0:bar: {}}``); a list is
        rendered item by item when any in-scope description targets its
        contents or a ``sub`` type applies to it, otherwise it is dumped
        as-is. Lists directly inside lists are always dumped as-is - wrap
        them in a mapping if their items need documentation.

        Respected meta mapping values (unknown keys are ignored, allowing
        future extensions like validation metadata):

        desc
            Basic description. Can be a multiline string.

        width
            Override the default ``comment_width`` for this setting only.

        sub
            Name of a settings type (see ``types``) that each direct child
            (mapping value or list item) of this setting's value follows.

        examples
            A list of example configurations, each rendered commented out
            below the setting (regardless of its current value). Each entry
            is a mapping with the following keys:

            value
                The example data. Required. Descriptions resolve inside it
                relative to this setting's path (including ``sub`` types),
                so nested keys can carry their own documentation.

            desc
                Headline comment rendered above the example block.
                Useful to label mutually exclusive alternatives.

            header/footer
                Literal lines rendered unprefixed before/after the block
                (e.g. ``### Possible configuration`` / ``###``). Strings
                are split on newlines, lists are taken as-is.

            descriptions
                A mapping of paths relative to ``value`` to meta mappings,
                taking precedence over types and global paths inside this
                entry only.

    types
        A mapping of names to settings types. A type is a mapping of
        relative flattened paths to the same meta mappings as
        ``descriptions``, where the reserved ``''`` path describes the value
        the type applies to itself. Types are referenced via ``sub``.

    delimiter
        Specify the delimiter for the flattened settings keys. Defaults to ``:``.

    indent
        Specify the number of spaces nested settings are indented with.
        Only the default of ``2`` is supported currently since itemwise
        list rendering relies on the ``- `` marker being exactly one
        indent level wide.

    extra_comment_indent
        Add extra indentation to rendered comments for a configuration value.
        Defaults to ``0``, which means descriptions are on the same level as their parameters.

    comment_width
        When a description is a single line only, this function ensures it is at most
        <comment_width> long, breaking it into multiple lines if necessary.
        This is not applied to multiline strings since they might have formatting
        that would be broken by this behavior.
    """
    if indent != 2:
        raise ValueError("Only indent=2 is supported")
    opts = _YamlRenderOpts(indent, extra_comment_indent, comment_width)
    scope = DescriptionScope(descriptions, types, delimiter=delimiter)
    return "\n".join(
        _render_yaml_mapping(settings, scope, opts, depth=0, comment_col=None)
    )


def _yaml_lines(new_lines, depth, comment_col, opts, marker=None):
    """
    Indent lines to ``depth``. With ``comment_col``, comment them out by
    inserting ``# `` at that column (a single insertion point, even for
    nested commented content). With ``marker`` (a one-shot mutable list),
    replace the final two prefix spaces of the first line with ``- `` -
    used for the first value line of a mapping-valued list item.
    """
    prefix = " " * (opts.indent * depth)
    if comment_col is not None:
        col = opts.indent * comment_col
        prefix = prefix[:col] + "# " + prefix[col:]
    res = []
    for line in new_lines:
        if marker:
            res.append((prefix[:-2] + marker.pop() + line).rstrip())
        else:
            res.append((prefix + line).rstrip())
    return res


def _wrap_desc(text, width):
    """
    Split a description into lines, wrapping single-line descriptions to
    ``width``. Multiline descriptions are kept verbatim since they might
    have intentional formatting.
    """
    lines = text.strip().splitlines()
    if len(lines) == 1:
        lines = textwrap.wrap(
            text.strip(),
            width,
            break_long_words=False,
            break_on_hyphens=False,
        )
    return lines


def _desc_comment_lines(meta, opts, *, depth, comment_col):
    """
    Render a node's ``desc`` as comment lines above it.
    """
    if not meta.get("desc"):
        return []
    desc = _wrap_desc(meta["desc"], meta.get("width", opts.comment_width))
    return _yaml_lines(
        [opts.extra_comment_indent * " " + f"# {line}" for line in desc],
        depth,
        comment_col,
        opts,
    )


def _should_render_itemwise(val, scope, meta):
    """
    Whether a value is a list that needs itemwise rendering so descriptions
    and examples can attach to its items.
    """
    return (
        isinstance(val, Sequence)
        and not isinstance(val, str)
        and bool(val)
        and (bool(meta.get("sub")) or scope.targets_within())
    )


def _validated_examples(meta, scope):
    """
    Return a meta mapping's ``examples``, validating their shape.
    """
    examples = meta.get("examples")
    if not examples:
        return []
    if isinstance(examples, (Mapping, str)):
        raise TypeError(
            f"'examples' at '{scope.render_path}' must be a list of mappings"
        )
    for entry in examples:
        if not isinstance(entry, Mapping) or "value" not in entry:
            raise TypeError(
                f"Invalid examples entry at '{scope.render_path}': "
                "expected a mapping with a 'value' key"
            )
    return examples


def _dump_key(key):
    """Render a mapping key through the YAML dumper so reserved scalars
    ('*', 'yes', '1', keys containing ':') stay quoted and the output
    remains valid YAML. The key is never folded or dumped in block style,
    it needs to stay on a single line."""
    # only double quotes can express line breaks on a single line
    style = '"' if isinstance(key, str) and len(key.splitlines()) > 1 else None
    ret = yaml.dump(
        key, Dumper=yaml.SafeDumper, width=float("inf"), default_style=style
    )
    if ret.endswith("\n...\n"):
        ret = ret[:-4]
    return f"{ret.strip()}:"


def _render_yaml_mapping(mapping, scope, opts, *, depth, comment_col, marker=None):
    lines = []
    for key, val in mapping.items():
        child = scope.child(key)
        meta = child.meta()
        lines.extend(
            _desc_comment_lines(meta, opts, depth=depth, comment_col=comment_col)
        )
        if isinstance(val, Mapping) and val:
            lines.extend(
                _yaml_lines([_dump_key(key)], depth, comment_col, opts, marker=marker)
            )
            lines.extend(
                _render_yaml_mapping(
                    val, child, opts, depth=depth + 1, comment_col=comment_col
                )
            )
        elif _should_render_itemwise(val, child, meta):
            lines.extend(
                _yaml_lines([_dump_key(key)], depth, comment_col, opts, marker=marker)
            )
            lines.extend(
                _render_yaml_list(
                    val, child, opts, depth=depth + 1, comment_col=comment_col
                )
            )
        else:
            lines.extend(
                _yaml_lines(
                    dump_yaml({key: val}).splitlines(),
                    depth,
                    comment_col,
                    opts,
                    marker=marker,
                )
            )
        lines.extend(
            _render_examples(meta, child, opts, depth=depth, comment_col=comment_col)
        )
    return lines


def _render_yaml_list(items, scope, opts, *, depth, comment_col):
    """
    Render a list item by item so descriptions and examples can attach to
    items (by index path or via a type). ``depth`` is the level of the
    ``- `` markers.
    """
    lines = []
    for idx, item in enumerate(items):
        child = scope.child(idx)
        meta = child.meta()
        lines.extend(
            _desc_comment_lines(meta, opts, depth=depth, comment_col=comment_col)
        )
        if isinstance(item, Mapping) and item:
            lines.extend(
                _render_yaml_mapping(
                    item,
                    child,
                    opts,
                    depth=depth + 1,
                    comment_col=comment_col,
                    marker=["- "],
                )
            )
        else:
            # scalars, empty containers and nested bare lists
            lines.extend(
                _yaml_lines(dump_yaml([item]).splitlines(), depth, comment_col, opts)
            )
        lines.extend(
            _render_examples(meta, child, opts, depth=depth, comment_col=comment_col)
        )
    return lines


def _render_yaml_value(value, scope, opts, *, depth, comment_col):
    """
    Render a bare value (an example entry's ``value`` or a docs code block).
    """
    if isinstance(value, Mapping) and value:
        return _render_yaml_mapping(
            value, scope, opts, depth=depth, comment_col=comment_col
        )
    if _should_render_itemwise(value, scope, scope.meta()):
        return _render_yaml_list(
            value, scope, opts, depth=depth, comment_col=comment_col
        )
    return _yaml_lines(dump_yaml(value).splitlines(), depth, comment_col, opts)


def _render_examples(meta, scope, opts, *, depth, comment_col):
    """
    Render a node's ``examples`` as commented-out blocks below it.
    """
    examples = _validated_examples(meta, scope)
    if not examples:
        return []
    if scope.example_depth >= _MAX_EXAMPLE_DEPTH:
        raise RuntimeError(
            f"Runaway example nesting at '{scope.render_path}' - "
            "a type likely applies itself via 'sub' while carrying 'examples'"
        )
    # Inside an already commented block, keep the outer comment column.
    block_col = comment_col if comment_col is not None else depth + 1
    lines = []
    for entry in examples:
        if (header := entry.get("header")) is not None:
            if not isinstance(header, list):
                header = header.splitlines()
            lines.extend(_yaml_lines(header, depth, comment_col, opts))
        if entry.get("desc"):
            lines.extend(
                _yaml_lines(
                    [
                        f"# {line}"
                        for line in _wrap_desc(entry["desc"], opts.comment_width)
                    ],
                    depth + 1,
                    comment_col,
                    opts,
                )
            )
        entry_scope = scope.with_entry_descriptions(entry.get("descriptions"))
        lines.extend(
            _render_yaml_value(
                entry["value"],
                entry_scope,
                opts,
                depth=depth + 1,
                comment_col=block_col,
            )
        )
        if (footer := entry.get("footer")) is not None:
            if not isinstance(footer, list):
                footer = footer.splitlines()
            lines.extend(_yaml_lines(footer, depth, comment_col, opts))
    return lines


def myst_with_descriptions(
    settings,
    descriptions,
    *,
    types=None,
    delimiter=":",
    config_role="conf",
    increase_heading=1,
    dlist_breakpoint=5,
    maxdepth=7,
):
    """
    Function that tries to auto-generate a configuration reference in MyST using
    the provided data. It's pretty hacky, but works for the moment.

    Probably should have been a Jinja template.

    settings
        The formula configuration.

    descriptions
        A mapping of formula settings to doc configuration. Unlike the nested ``settings`` dict,
        keys must be flattened (``{foo: {bar: {baz: false}}}`` => ``{foo:bar:baz: {}}``).
        List items can be addressed via their index; a list is documented
        item by item when any in-scope description targets its contents or
        a ``sub`` type applies to it. Since list contents are sample data
        rather than the settings schema, only documented nodes (own
        description/examples or documented descendants) are rendered
        inside lists.

        Respected mapping values:

        myst
            Highest priority for defining the description.

        docs
            Alternative to ``myst``, might be read by a future ``rst_with_descriptions`` or similar as well.

        desc
            Basic description, which is also rendered into the example pillar by ``yaml_with_descriptions``.
            Used when both ``myst`` and ``docs`` are unspecified.

        sub
            Name of a settings type (see ``types``) that each direct child
            (mapping value or list item) of this setting's value follows.

        examples
            A list of example configurations (see ``yaml_with_descriptions``).
            Each entry is rendered as its ``desc`` (if any) followed by a
            fenced YAML block with descriptions resolved as comments inside.
            ``header``/``footer`` are pillar cosmetics and skipped here.

        dlist
            Render children of this configuration value as a definition list instead of their own headings.

        maxdepth
            Override the default ``maxdepth`` relative to this configuration value.
            Setting this to ``0`` means no children are rendered, ``1`` only direct children etc.

    types
        A mapping of names to settings types, referenced via ``sub``
        (see ``yaml_with_descriptions``).

    delimiter
        Specify the delimiter for the flattened settings keys. Defaults to ``:``.

    config_role
        Specify the role individual settings are tagged with. Defaults to ``conf``.
        Set this to a falsy value to skip.

    increase_heading
        This function maps the depth of a setting value to a markdown header one. This value decides
        the header level of the base layer settings. Defaults to 1, which means the first level keys
        are mapped to a second-level heading (``## <conf>``).

    dlist_breakpoint
        Define the depth at which setting values do not receive their own heading, but are rather
        rendered as a definition list. Defaults to ``5``. Cannot be larger than ``7`` since MyST
        only supports headings up to 6 levels deep.

    maxdepth
        Render nested settings up to this maximum depth, drop everything below. Defaults to ``7``.
    """
    scope = DescriptionScope(descriptions, types, delimiter=delimiter)
    return _render_myst(
        settings,
        scope,
        config_role=config_role,
        increase_heading=increase_heading,
        dlist_breakpoint=dlist_breakpoint,
        maxdepth=maxdepth,
        example_opts=_YamlRenderOpts(2, 2, 70),
    )


def _myst_example_blocks(meta, scope, example_opts):
    """
    Render a node's ``examples`` for the docs reference: per entry, its
    ``desc`` paragraph (if any) followed by a fenced YAML block with
    descriptions resolved as comments inside.
    """
    examples = _validated_examples(meta, scope)
    if not examples:
        return []
    if scope.example_depth >= _MAX_EXAMPLE_DEPTH:
        raise RuntimeError(
            f"Runaway example nesting at '{scope.render_path}' - "
            "a type likely applies itself via 'sub' while carrying 'examples'"
        )
    blocks = []
    for entry in examples:
        block = []
        if entry.get("desc"):
            block.extend(_wrap_desc(entry["desc"], 120))
            block.append("")
        entry_scope = scope.with_entry_descriptions(entry.get("descriptions"))
        block.append("```yaml")
        block.extend(
            _render_yaml_value(
                entry["value"], entry_scope, example_opts, depth=0, comment_col=None
            )
        )
        block.append("```")
        blocks.append(block)
    return blocks


def _render_myst(
    container,
    scope,
    *,
    config_role,
    increase_heading,
    dlist_breakpoint,
    maxdepth,
    example_opts,
    documented_only=False,
):
    ret = []
    # MyST only supports headings up to 6 levels deep
    dlist_breakpoint = min(dlist_breakpoint, 7)
    dlist_breakpoint = max(dlist_breakpoint, increase_heading + 1)

    if isinstance(container, Mapping):
        entries = container.items()
    else:
        entries = enumerate(container)

    for key, val in entries:
        child = scope.child(key)
        meta = child.meta()
        lines = [""]
        # effectively the number of # in front of the heading
        depth = len(child.path) + increase_heading
        if depth > maxdepth:
            continue
        use_heading = depth < dlist_breakpoint
        indent = 0 if use_heading else (depth - dlist_breakpoint) * 4

        desc_lines = []
        for field in ("myst", "docs", "desc"):
            if field in meta:
                # null is treated like an empty description
                desc_lines = (meta[field] or "").strip().splitlines()
                break
        if len(desc_lines) == 1:
            desc_lines = textwrap.wrap(
                desc_lines[0], 120, break_long_words=False, break_on_hyphens=False
            )

        example_blocks = _myst_example_blocks(meta, child, example_opts)
        itemwise = _should_render_itemwise(val, child, meta)

        # Below itemwise lists, the data is sample content rather than the
        # settings schema - only document nodes that carry documentation
        # themselves or hold documented descendants.
        if documented_only and not (
            desc_lines or example_blocks or child.targets_within()
        ):
            continue

        if not desc_lines and (val or example_blocks) and not use_heading:
            # We need some content for the definition list
            desc_lines = ["(no description)"]
        if not use_heading and desc_lines:
            desc_lines = [(indent + 4) * " " + line for line in desc_lines]
            desc_lines[0] = desc_lines[0][:indent] + ":" + desc_lines[0][indent + 1 :]

        if config_role and (use_heading or desc_lines or val or example_blocks):
            lines.extend(
                [
                    indent * " " + f":::{{{config_role}}} {child.render_path}",
                    indent * " " + ":::",
                ]
            )
            lines.extend([indent * " " + ":::{cssclass} conf", indent * " " + ":::"])
        if use_heading:
            lines.append(depth * "#" + f" `{_path_part(key)}`")
        elif desc_lines or val or example_blocks:
            lines.append(indent * " " + f"`{_path_part(key)}`")
        else:
            lines = []

        lines.extend(desc_lines)

        for block in example_blocks:
            lines.append("")
            if use_heading:
                lines.extend(block)
            else:
                lines.extend(
                    (indent + 4) * " " + block_line if block_line else block_line
                    for block_line in block
                )

        if (val and isinstance(val, Mapping)) or itemwise:
            dlist_bp_param = dlist_breakpoint
            maxdepth_param = maxdepth
            if meta.get("dlist"):
                dlist_bp_param = depth + 1
            if "maxdepth" in meta:
                maxdepth_param = depth + meta["maxdepth"]
            sub = _render_myst(
                val,
                child,
                config_role=config_role,
                increase_heading=increase_heading,
                dlist_breakpoint=dlist_bp_param,
                maxdepth=maxdepth_param,
                example_opts=example_opts,
                documented_only=documented_only or itemwise,
            )
            if sub:
                lines.append(sub)
        ret += lines
    return "\n".join(ret)
