"""Frozen plugin API v1 compatibility checks."""

from __future__ import annotations

from collections.abc import Iterable

from map_runtime.contracts import ComponentRole, PluginManifest

PLUGIN_API_VERSION = 1


class ProviderCompatibilityError(ValueError):
    pass


def require_compatible(
    manifest: PluginManifest,
    *,
    roles: Iterable[ComponentRole] = (),
    api_version: int = PLUGIN_API_VERSION,
) -> None:
    if manifest.api_version != api_version:
        raise ProviderCompatibilityError(
            f"provider {manifest.name!r} uses plugin API v{manifest.api_version}; "
            f"runtime requires v{api_version}"
        )
    required = frozenset(roles)
    missing = required - manifest.roles
    if missing:
        names = ", ".join(sorted(role.value for role in missing))
        raise ProviderCompatibilityError(
            f"provider {manifest.name!r} is missing required role(s): {names}"
        )
