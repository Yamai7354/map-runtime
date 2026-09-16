"""Plugin discovery, registry, and lifecycle management."""

from __future__ import annotations

from collections.abc import Iterable
from importlib.metadata import entry_points
from typing import Any

from map_runtime.api import require_compatible
from map_runtime.contracts import ComponentHealth, ComponentStatus, PluginManifest
from map_runtime.ports import PluginProvider, PublishEvent
from map_runtime.security import PermissionPolicy


class DuplicatePluginError(ValueError):
    pass


class PluginRegistry:
    def __init__(self, permission_policy: PermissionPolicy | None = None) -> None:
        self._plugins: dict[str, PluginManifest] = {}
        self.permission_policy = permission_policy or PermissionPolicy()

    def register(self, manifest: PluginManifest) -> None:
        require_compatible(manifest)
        self.permission_policy.require(manifest)
        if manifest.name in self._plugins:
            raise DuplicatePluginError(f"plugin already registered: {manifest.name}")
        self._plugins[manifest.name] = manifest

    def get(self, name: str) -> PluginManifest:
        return self._plugins[name]

    def manifests(self) -> tuple[PluginManifest, ...]:
        return tuple(self._plugins.values())

    @staticmethod
    def discover(group: str = "map_runtime.plugins") -> tuple[type[Any], ...]:
        return tuple(point.load() for point in entry_points(group=group))


class PluginLifecycle:
    def __init__(self, providers: Iterable[PluginProvider], publish: PublishEvent) -> None:
        self.providers = list(providers)
        self.publish = publish
        self._started: list[PluginProvider] = []

    async def start(self, settings: dict[str, dict[str, Any]] | None = None) -> None:
        configured = settings or {}
        for provider in self.providers:
            await provider.initialize(configured.get(provider.manifest.name, {}))
            await provider.start(self.publish)
            self._started.append(provider)

    async def health(self) -> dict[str, ComponentHealth]:
        results: dict[str, ComponentHealth] = {}
        for provider in self.providers:
            try:
                results[provider.manifest.name] = await provider.health()
            except Exception as exc:  # noqa: BLE001 - isolate provider failures
                results[provider.manifest.name] = ComponentHealth(
                    ComponentStatus.OFFLINE,
                    f"health check failed: {type(exc).__name__}",
                )
        return results

    async def stop(self) -> None:
        for provider in reversed(self._started):
            try:
                await provider.stop()
            finally:
                await provider.dispose()
        self._started.clear()
