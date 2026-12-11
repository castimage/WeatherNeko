from __future__ import annotations

import importlib.util

pytest_plugins: list[str] = []
if importlib.util.find_spec("pytest_homeassistant_custom_component") is not None:
    pytest_plugins.append("pytest_homeassistant_custom_component")
