import importlib.util
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def formula():
    """
    The Jinja extension module, loaded standalone.
    """
    return _load_module("formula", REPO_ROOT / "jinja_extensions" / "formula.py")


@pytest.fixture(scope="session")
def migrations():
    """
    The answers migration script (imports task_helpers from tasks/).
    """
    sys.path.insert(0, str(REPO_ROOT / "tasks"))
    return _load_module("migrations", REPO_ROOT / "tasks" / "migrations.py")


@pytest.fixture(scope="session")
def migrate_helper(migrations):
    import task_helpers.migrate

    return task_helpers.migrate


@pytest.fixture(scope="session")
def slsdoc():
    """
    The state documentation script shipped with generated projects.

    It has no ``.py`` suffix and lives in a directory that is copied into
    projects, so it is executed from source (no bytecode cache is written).
    """
    pytest.importorskip("toml")
    path = REPO_ROOT / "common" / "bin" / "slsdoc"
    mod = types.ModuleType("slsdoc")
    mod.__file__ = str(path)
    exec(compile(path.read_text(), str(path), "exec"), mod.__dict__)
    return mod
