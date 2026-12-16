"""The meter's settings, read through the shared configuration loader and held to their types.

``load_settings`` resolves the layers ``inference_meter_service.settings_source``
describes and validates them whole, so a configuration the meter cannot serve
under refuses its start naming the setting. Reading a file a setting names is
the composition root's, so loading the settings reads no credential.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator

from inference_meter_service.settings_source import load_settings_source

#: How the meter names its authority in a signing diagnostic.
AUTHORITY_LABEL = "inference-service"
TIME_SOURCE_SETTING = "time.source"
CONTROL_TOKEN_SETTING = "time.control_token"


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RouteSettings(_Section):
    """One route the meter serves: the route the provider registered, and its model server."""

    route_id: str = Field(min_length=1)
    upstream_base_url: str
    upstream_credential_file: Path | None = None
    continuous_usage: StrictBool = False

    @field_validator("upstream_base_url")
    @classmethod
    def _forwardable(cls, url: str) -> str:
        """Refuse a base URL every forward would fail on, before any buyer is charged.

        Userinfo is refused because the upstream credential comes from its own file.
        """
        try:
            parts = urlsplit(url)
            parts.port  # noqa: B018 - raises on a malformed port
        except ValueError as exc:
            raise ValueError("the upstream base URL is malformed") from exc
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("the upstream base URL must be an absolute http or https URL")
        if "@" in parts.netloc:
            raise ValueError("the upstream base URL must not carry credentials")
        if "?" in url or "#" in url:
            raise ValueError("the upstream base URL must not carry a query or fragment")
        return url.rstrip("/")


class AuthoritySettings(_Section):
    """The inference authority the meter reserves and settles at, and how it calls it."""

    service_url: str = Field(min_length=1)
    identity_credential_file: Path
    identity_scheme: str = "ed25519"
    principals: list[dict[str, Any]] = Field(min_length=1, max_length=2)
    max_response_skew: StrictInt = Field(default=300, ge=1)
    request_timeout_seconds: float = Field(default=10.0, gt=0)
    verify_ttl_seconds: float = Field(default=30.0, ge=0)
    settle_attempts: StrictInt = Field(default=3, ge=1)
    settle_retry_seconds: float = Field(default=1.0, ge=0)
    routes_refresh_seconds: float = Field(default=30.0, gt=0)
    routes_retry_seconds: float = Field(default=5.0, gt=0)

    @field_validator("service_url")
    @classmethod
    def _unslashed(cls, url: str) -> str:
        return url.rstrip("/")


class MarketSettings(_Section):
    """Where a buyer refused for credit buys more, named in every 402."""

    storefront_url: str | None = None
    registry_url: str | None = None

    @field_validator("storefront_url", "registry_url")
    @classmethod
    def _stated(cls, url: str | None) -> str | None:
        return url.rstrip("/") or None if url else None


class UpstreamSettings(_Section):
    connect_timeout_seconds: float = Field(default=10.0, gt=0)


class TimeSettings(_Section):
    """``source`` is checked where the composition root installs it, which names the setting."""

    source: str = "wall"
    control_token: str | None = None


class MeterSettings(_Section):
    """Every setting of the meter. Two routes under one ``route_id`` are refused."""

    log_level: str = "info"
    routes: list[RouteSettings] = Field(min_length=1)
    authority: AuthoritySettings
    market: MarketSettings = MarketSettings()
    upstream: UpstreamSettings = UpstreamSettings()
    time: TimeSettings = TimeSettings()

    @model_validator(mode="after")
    def _one_entry_per_route(self) -> MeterSettings:
        ids = [route.route_id for route in self.routes]
        repeated = sorted({route_id for route_id in ids if ids.count(route_id) > 1})
        if repeated:
            raise ValueError(f"routes names {', '.join(repeated)} more than once")
        return self


def load_settings() -> MeterSettings:
    """The settings every layer gives, validated, or ``pydantic.ValidationError`` naming each bad key."""
    # Only the meter's own top-level keys: the loader holds its own options
    # beside them, such as its environment variables' separator.
    source = _lowered(load_settings_source().as_dict())
    return MeterSettings.model_validate({key: source[key] for key in MeterSettings.model_fields if key in source})


def _lowered(value: object) -> Any:
    """Mapping keys in lower case at every depth: dynaconf upper-cases a section's own."""
    if isinstance(value, Mapping):
        return {str(key).lower(): _lowered(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_lowered(item) for item in value]
    return value


def read_secret_file(path: Path, setting: str) -> str:
    """The secret a mounted file holds, stripped; a file that is missing, unreadable or empty refuses the start, naming ``setting``.

    Its mode is not checked, since mounted secrets are routinely group-readable.
    """
    try:
        if not path.is_file():
            raise ValueError(f"{setting} names no regular file")
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ValueError(f"{setting} names a file that cannot be read") from exc
    if not value:
        raise ValueError(f"{setting} names an empty file")
    return value
