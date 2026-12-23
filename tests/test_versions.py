import re
import tomllib

import jinja2
import pytest
import yaml
from conftest import REPO_ROOT

HOOK_PIN = re.compile(r"^[0-9a-f]{40}  # v?\d[\w.]*$")
PLAIN_VERSION = re.compile(r"^\d[\w.]*$")
USAGE = re.compile(r"""versions\[["'](\w+)["']\]""")
# Files rendered into generated projects that contain versions.
TEMPLATES = (
    "common/.pre-commit-config.yaml.jinja",
    "common/pyproject.toml.jinja",
    "common/noxfile.py.jinja",
    "common/mise.toml.jinja",
)
# Tools the template itself shares with generated projects (mise.toml).
OWN_TOOLS = ("copier", "prek", "uv")
# Hook repositories the template itself shares with generated projects.
OWN_HOOKS = {
    "https://github.com/pre-commit/pre-commit-hooks": "pre_commit_hooks",
    "https://github.com/asottile/pyupgrade": "pyupgrade",
    "https://github.com/PyCQA/isort": "isort",
    "https://github.com/psf/black": "black",
}


@pytest.fixture(scope="module")
def versions(formula):
    return formula.load_versions()


def _template_files():
    for path in sorted(REPO_ROOT.glob("common/**/*")) + sorted(
        REPO_ROOT.glob("project_*/**/*")
    ):
        if path.is_file() and not path.is_symlink():
            try:
                yield path, path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue


def test_versions_are_pins_or_plain_versions(versions):
    assert versions
    for name, value in versions.items():
        assert isinstance(value, str), name
        assert HOOK_PIN.match(value) or PLAIN_VERSION.match(value), (name, value)


def test_every_version_is_used_and_every_used_one_exists(versions):
    used = set()
    for _, text in _template_files():
        used.update(USAGE.findall(text))
    assert used == set(versions)


@pytest.mark.parametrize("template", TEMPLATES)
def test_templates_do_not_hardcode_versions(template):
    text = (REPO_ROOT / template).read_text(encoding="utf-8")
    assert not re.search(r"rev: [0-9a-f]{40}", text)
    # `tool==1.2.3`, as opposed to `tool=={= versions[...] =}`
    assert not re.search(r"[\w\]]==\d", text)


@pytest.mark.parametrize(
    "pin,expected",
    (
        ("3e8a8703264a2f4a69428a0aa4dcb512790b2c8c  # v6.0.0", "6.0.0"),
        ("9f905615631c545f5aea2516508109350d1d2f7d  # 9.0.2", "9.0.2"),
        ("8dc88d495a00d8777322d609d3bbeb32fe16bfda  # v0.12.0.1", "0.12.0.1"),
        ("2026.10.20", "2026.10.20"),
        ("7.18.0", "7.18.0"),
    ),
)
def test_plain_version(formula, pin, expected):
    assert formula.plain_version(pin) == expected


def test_extension_provides_versions_to_templates(formula, versions):
    env = jinja2.Environment(extensions=[formula.ToolVersions])
    out = env.from_string(
        'rev: {{ versions["black"] }}\nblack=={{ versions["black"] | version }}'
    ).render()
    pin = versions["black"]
    assert out == f"rev: {pin}\nblack=={pin.split('# ')[1]}"


def test_own_hooks_are_pinned_to_the_same_releases(versions):
    # The template's own hook configuration is not rendered,
    # it has to be kept in sync by hand (or by Renovate).
    config = (REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    own = {repo["repo"]: repo["rev"] for repo in yaml.safe_load(config)["repos"]}
    for repo, name in OWN_HOOKS.items():
        commit, version = versions[name].split("  # ")
        assert own[repo] == commit, name
        assert f"rev: {commit}  # {version}\n" in config, name


def _render_mise(formula, **context):
    env = jinja2.Environment(
        extensions=[formula.ToolVersions],
        block_start_string="{!",
        block_end_string="!}",
        variable_start_string="{=",
        variable_end_string="=}",
        comment_start_string="{@",
        comment_end_string="@}",
        undefined=jinja2.StrictUndefined,
    )
    text = (REPO_ROOT / "common" / "mise.toml.jinja").read_text(encoding="utf-8")
    return tomllib.loads(env.from_string(text).render(**context))


def _tool(spec):
    if isinstance(spec, str):
        return spec, []
    return spec["version"], spec.get("with", [])


@pytest.mark.parametrize("extmods", ([], ["execution", "state"]))
def test_generated_tools_and_tasks(formula, versions, extmods):
    config = _render_mise(formula, extmods=extmods)
    tools = {name: _tool(spec) for name, spec in config["tools"].items()}
    extensions = f"copier-template-extensions=={versions['copier_template_extensions']}"
    assert tools == {
        "copier": (versions["copier"], [extensions]),
        "pipx:nox": (versions["nox"], []),
        "prek": (versions["prek"], []),
        "uv": (versions["uv"], []),
    }
    # Pylint only runs on extension modules, the session has
    # nothing to check in a formula without any.
    assert ("lint" in config["tasks"]) is bool(extmods)
    assert {"hooks", "docs", "docs-dev", "update"} <= set(config["tasks"])
    # The template loads its own Jinja extensions.
    assert "--trust" in config["tasks"]["update"]["run"]


def test_own_tools_are_pinned_to_the_same_releases(formula, versions):
    # The template's own mise configuration is not rendered either.
    own = tomllib.loads((REPO_ROOT / "mise.toml").read_text(encoding="utf-8"))
    generated = _render_mise(formula, extmods=[])
    for name in OWN_TOOLS:
        assert _tool(own["tools"][name]) == _tool(generated["tools"][name]), name
    assert own["hooks"] == generated["hooks"]
