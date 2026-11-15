"""Plugin discovery: manifests from the built-in package and explicitly trusted directories.

Discovery IMPORTS plugin code, so it only reads (a) this package's own plugin folders and (b)
directories the operator lists in PLUGIN_DIRS. There is no upload or download path: "installing"
a plugin through the API only changes the state of one that was discovered here.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
from pathlib import Path
from typing import Any

from aeops.plugins.base import PluginAdapter
from aeops.plugins.registry import load_manifest

log = logging.getLogger(__name__)
BUILTIN_DIR = Path(__file__).parent


def _load_class(spec: str, plugin_dir: Path, builtin: bool) -> Any:
    module_name, _, cls_name = spec.partition(":")
    if not cls_name:
        raise ValueError("manifest.adapter must look like 'module:Class'")
    if builtin:
        if not module_name.startswith("aeops.plugins."):
            raise ValueError("built-in plugins must live under aeops.plugins")
        module = importlib.import_module(module_name)
    else:
        file = (plugin_dir / module_name).with_suffix(".py") if "." not in module_name else None
        if file is None or not file.is_file() or file.resolve().parent != plugin_dir.resolve():
            raise ValueError("external adapter must be a .py file inside its own plugin folder")
        mod_spec = importlib.util.spec_from_file_location(
            f"aeops_ext_{plugin_dir.name}_{module_name}", file
        )
        assert mod_spec and mod_spec.loader
        module = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(module)
    return getattr(module, cls_name)


def discover(extra_dirs: list[Path] | None = None) -> tuple[list[PluginAdapter], dict[str, str]]:
    """Return (adapters, errors). A broken plugin is skipped and reported, never fatal."""
    adapters: list[PluginAdapter] = []
    errors: dict[str, str] = {}
    seen: set[str] = set()
    roots = [(BUILTIN_DIR, True)] + [(d, False) for d in (extra_dirs or [])]
    for root, builtin in roots:
        for manifest_path in sorted(root.glob("*/manifest.yaml")):
            folder = manifest_path.parent
            try:
                manifest = load_manifest(manifest_path)
                if not manifest.adapter:
                    continue  # manifest-only folders (for example test stubs) are not plugins
                if manifest.name in seen:
                    raise ValueError("duplicate plugin name")
                cls = _load_class(manifest.adapter, folder, builtin)
                adapter = cls()
                if adapter.manifest.name != manifest.name:
                    raise ValueError("adapter manifest name differs from manifest.yaml")
                seen.add(manifest.name)
                adapters.append(adapter)
            except Exception as exc:  # noqa: BLE001  (one bad plugin must not stop startup)
                errors[folder.name] = f"{type(exc).__name__}: {exc}"[:200]
                log.warning("plugin %s skipped: %s", folder.name, errors[folder.name])
    return adapters, errors
