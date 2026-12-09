from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
HERMES_AGENT_REPO = Path(
    os.environ.get("HERMES_AGENT_REPO") or Path.home() / ".hermes" / "hermes-agent"
).expanduser()

if HERMES_AGENT_REPO.is_dir() and str(HERMES_AGENT_REPO) not in sys.path:
    sys.path.insert(0, str(HERMES_AGENT_REPO))

_spec = importlib.util.spec_from_file_location(
    "hermes_9router_plugin_testpkg", PLUGIN_ROOT / "__init__.py", submodule_search_locations=[str(PLUGIN_ROOT)],
)
assert _spec is not None and _spec.loader is not None
plugin = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = plugin
_spec.loader.exec_module(plugin)


class _Ctx:
    def __init__(self) -> None:
        self.web_providers: list = []

    def register_web_search_provider(self, provider) -> None:
        self.web_providers.append(provider)


@pytest.fixture(autouse=True)
def hermes_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in [n for n in os.environ if n.startswith("NINEROUTER_")]:
        monkeypatch.delenv(name)
    return tmp_path


@pytest.fixture
def registered():
    ctx = _Ctx()
    plugin.register(ctx)
    return ctx.web_providers


@pytest.fixture
def provider(registered):
    return registered[0]
