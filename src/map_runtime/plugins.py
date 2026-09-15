"""Plugin manifest registry."""

from map_runtime.contracts import PluginManifest


class DuplicatePluginError(ValueError):
    pass


class PluginRegistry:
    def __init__(self) -> None:
        self._plugins: dict[str, PluginManifest] = {}

    def register(self, manifest: PluginManifest) -> None:
        if manifest.name in self._plugins:
            raise DuplicatePluginError(f"plugin already registered: {manifest.name}")
        self._plugins[manifest.name] = manifest

    def get(self, name: str) -> PluginManifest:
        return self._plugins[name]

    def manifests(self) -> tuple[PluginManifest, ...]:
        return tuple(self._plugins.values())
