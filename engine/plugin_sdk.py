"""Dependency-free SDK for local research plugins.

The SDK keeps plugin contracts small and auditable: a JSON manifest declares
commands and permissions, command handlers receive an explicit context, and
telemetry is written as redacted JSONL.  It also provides deterministic ZIP
packaging so a plugin directory can be shared without local runtime state.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence


SDK_VERSION = "1.0.0"

FILESYSTEM_READ = "filesystem.read"
FILESYSTEM_WRITE = "filesystem.write"
NETWORK_READ = "network.read"
NETWORK_WRITE = "network.write"
TELEMETRY_WRITE = "telemetry.write"
CLIPBOARD_READ = "clipboard.read"
PROCESS_EXECUTE = "process.execute"

KNOWN_PERMISSIONS = frozenset(
    {
        FILESYSTEM_READ,
        FILESYSTEM_WRITE,
        NETWORK_READ,
        NETWORK_WRITE,
        TELEMETRY_WRITE,
        CLIPBOARD_READ,
        PROCESS_EXECUTE,
    }
)

_ID_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
_COMMAND_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_HANDLER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
_ENTRYPOINT_RE = re.compile(r"^([^:]+\.py):([A-Za-z_][A-Za-z0-9_]*)$")
_ARGUMENT_TYPES = frozenset({"string", "integer", "number", "boolean", "path"})


class PluginSDKError(Exception):
    """Base class for actionable plugin SDK errors."""


class ManifestError(PluginSDKError, ValueError):
    """Raised when a plugin manifest is malformed or inconsistent."""


class RegistrationError(PluginSDKError, ValueError):
    """Raised when a command is registered incorrectly."""


class PermissionDeniedError(PluginSDKError):
    """Raised when a command requests a permission the host did not grant."""


class TelemetryError(PluginSDKError):
    """Raised when telemetry cannot be persisted."""


class PackagingError(PluginSDKError):
    """Raised when a plugin cannot be packaged or verified safely."""


def _require_string(data: Mapping[str, Any], key: str, *, allow_empty: bool = False) -> str:
    value = data.get(key)
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ManifestError(f"{key} must be a {'string' if allow_empty else 'non-empty string'}")
    return value.strip()


def _safe_relative_path(value: str, field: str) -> str:
    normalized = value.replace("\\", "/")
    path = pathlib.PurePosixPath(normalized)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise ManifestError(f"{field} must be a safe relative path")
    return path.as_posix()


def _coerce_arguments(arguments: Iterable[Mapping[str, Any] | "CommandArgument"]) -> tuple["CommandArgument", ...]:
    rows: list[CommandArgument] = []
    for item in arguments:
        if isinstance(item, CommandArgument):
            rows.append(item)
        elif isinstance(item, Mapping):
            rows.append(CommandArgument.from_dict(item))
        else:
            raise ManifestError("arguments must contain objects")
    return tuple(rows)


@dataclass(frozen=True)
class CommandArgument:
    name: str
    type: str = "string"
    required: bool = False
    default: Any = None
    help: str = ""
    choices: tuple[Any, ...] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _COMMAND_RE.fullmatch(self.name):
            raise ManifestError(f"invalid argument name: {self.name!r}")
        if self.type not in _ARGUMENT_TYPES:
            raise ManifestError(f"unsupported argument type for {self.name}: {self.type}")
        if not isinstance(self.required, bool):
            raise ManifestError(f"argument {self.name} required must be boolean")
        if not isinstance(self.help, str):
            raise ManifestError(f"argument {self.name} help must be a string")
        if self.choices is not None:
            if not isinstance(self.choices, tuple) or not self.choices:
                raise ManifestError(f"argument {self.name} choices must be a non-empty list")
            if self.type == "boolean":
                raise ManifestError(f"boolean argument {self.name} cannot declare choices")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CommandArgument":
        if not isinstance(data, Mapping):
            raise ManifestError("argument must be an object")
        name = _require_string(data, "name")
        argument_type = data.get("type", "string")
        required = data.get("required", False)
        choices = data.get("choices")
        return cls(
            name=name,
            type=argument_type,
            required=required,
            default=data.get("default"),
            help=data.get("help", ""),
            choices=tuple(choices) if choices is not None else None,
        )

    def to_dict(self) -> dict[str, Any]:
        row: dict[str, Any] = {
            "name": self.name,
            "type": self.type,
            "required": self.required,
            "default": self.default,
            "help": self.help,
        }
        if self.choices is not None:
            row["choices"] = list(self.choices)
        return row


@dataclass(frozen=True)
class CommandSpec:
    name: str
    description: str
    handler: str
    permissions: tuple[str, ...] = ()
    arguments: tuple[CommandArgument, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _COMMAND_RE.fullmatch(self.name):
            raise ManifestError(f"invalid command name: {self.name!r}")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ManifestError(f"command {self.name} requires a description")
        if not isinstance(self.handler, str) or not _HANDLER_RE.fullmatch(self.handler):
            raise ManifestError(f"command {self.name} has an invalid handler")
        unknown = set(self.permissions) - KNOWN_PERMISSIONS
        if unknown:
            raise ManifestError(f"command {self.name} declares unknown permission: {sorted(unknown)[0]}")
        if len(set(self.permissions)) != len(self.permissions):
            raise ManifestError(f"command {self.name} declares duplicate permissions")
        object.__setattr__(self, "arguments", _coerce_arguments(self.arguments))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CommandSpec":
        if not isinstance(data, Mapping):
            raise ManifestError("command must be an object")
        permissions = data.get("permissions", [])
        if not isinstance(permissions, list):
            raise ManifestError("command permissions must be a list")
        return cls(
            name=_require_string(data, "name"),
            description=_require_string(data, "description"),
            handler=_require_string(data, "handler"),
            permissions=tuple(permissions),
            arguments=_coerce_arguments(data.get("arguments", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "handler": self.handler,
            "permissions": list(self.permissions),
            "arguments": [argument.to_dict() for argument in self.arguments],
        }


@dataclass(frozen=True)
class TelemetryConfig:
    enabled: bool = True
    sink: str = "jsonl"
    redact: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ManifestError("telemetry.enabled must be boolean")
        if self.sink not in {"jsonl", "memory", "none"}:
            raise ManifestError("telemetry.sink must be jsonl, memory, or none")
        if not isinstance(self.redact, bool):
            raise ManifestError("telemetry.redact must be boolean")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TelemetryConfig":
        if not isinstance(data, Mapping):
            raise ManifestError("telemetry must be an object")
        return cls(
            enabled=data.get("enabled", True),
            sink=data.get("sink", "jsonl"),
            redact=data.get("redact", True),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "sink": self.sink, "redact": self.redact}


@dataclass(frozen=True)
class PluginManifest:
    schema_version: int
    id: str
    name: str
    version: str
    description: str
    entrypoint: str
    permissions: tuple[str, ...]
    commands: tuple[CommandSpec, ...]
    telemetry: TelemetryConfig = TelemetryConfig()
    samples: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ManifestError("schema_version must be 1")
        if not isinstance(self.id, str) or not _ID_RE.fullmatch(self.id):
            raise ManifestError("id must be lowercase kebab-case")
        for field in ("name", "version", "description", "entrypoint"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ManifestError(f"{field} must be a non-empty string")
        if not _SEMVER_RE.fullmatch(self.version):
            raise ManifestError("version must use semantic versioning")
        entrypoint = _ENTRYPOINT_RE.fullmatch(self.entrypoint)
        if not entrypoint:
            raise ManifestError("entrypoint must use module.py:factory syntax")
        _safe_relative_path(entrypoint.group(1), "entrypoint")
        unknown = set(self.permissions) - KNOWN_PERMISSIONS
        if unknown:
            raise ManifestError(f"unknown permission: {sorted(unknown)[0]}")
        if len(set(self.permissions)) != len(self.permissions):
            raise ManifestError("manifest declares duplicate permissions")
        if not self.commands:
            raise ManifestError("manifest must declare at least one command")
        command_names = [command.name for command in self.commands]
        if len(set(command_names)) != len(command_names):
            raise ManifestError("manifest contains a duplicate command name")
        for command in self.commands:
            missing = set(command.permissions) - set(self.permissions)
            if missing:
                raise ManifestError(
                    f"command {command.name} uses permission not declared by manifest: {sorted(missing)[0]}"
                )
        normalized_samples: list[str] = []
        for sample in self.samples:
            if not isinstance(sample, str):
                raise ManifestError("samples must contain relative paths")
            normalized_samples.append(_safe_relative_path(sample, "samples"))
        object.__setattr__(self, "samples", tuple(normalized_samples))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PluginManifest":
        normalized = validate_manifest(data)
        return cls(
            schema_version=normalized["schema_version"],
            id=normalized["id"],
            name=normalized["name"],
            version=normalized["version"],
            description=normalized["description"],
            entrypoint=normalized["entrypoint"],
            permissions=tuple(normalized["permissions"]),
            commands=tuple(CommandSpec.from_dict(item) for item in normalized["commands"]),
            telemetry=TelemetryConfig.from_dict(normalized["telemetry"]),
            samples=tuple(normalized.get("samples", [])),
        )

    @classmethod
    def from_file(cls, path: str | os.PathLike[str]) -> "PluginManifest":
        return load_manifest(path)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "entrypoint": self.entrypoint,
            "permissions": list(self.permissions),
            "commands": [command.to_dict() for command in self.commands],
            "telemetry": self.telemetry.to_dict(),
            "samples": list(self.samples),
        }


def validate_manifest(data: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize a manifest mapping.

    The returned value is a detached dictionary with defaults filled in.  Use
    :class:`PluginManifest` when a typed representation is more convenient.
    """

    if not isinstance(data, Mapping):
        raise ManifestError("manifest must be a JSON object")
    schema_version = data.get("schema_version")
    if isinstance(schema_version, bool) or schema_version != 1:
        raise ManifestError("schema_version must be 1")

    permissions = data.get("permissions")
    if not isinstance(permissions, list) or not permissions:
        raise ManifestError("permissions must be a non-empty list")
    if any(not isinstance(item, str) for item in permissions):
        raise ManifestError("permissions must contain strings")
    unknown = set(permissions) - KNOWN_PERMISSIONS
    if unknown:
        raise ManifestError(f"unknown permission: {sorted(unknown)[0]}")
    if len(set(permissions)) != len(permissions):
        raise ManifestError("manifest declares duplicate permissions")

    commands = data.get("commands")
    if not isinstance(commands, list) or not commands:
        raise ManifestError("commands must be a non-empty list")
    normalized_commands: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for raw_command in commands:
        command = CommandSpec.from_dict(raw_command)
        if command.name in seen_names:
            raise ManifestError(f"manifest contains a duplicate command: {command.name}")
        seen_names.add(command.name)
        missing = set(command.permissions) - set(permissions)
        if missing:
            raise ManifestError(
                f"command {command.name} uses permission not declared by manifest: {sorted(missing)[0]}"
            )
        normalized_commands.append(command.to_dict())

    samples = data.get("samples", [])
    if not isinstance(samples, list):
        raise ManifestError("samples must be a list")
    normalized_samples = [_safe_relative_path(item, "samples") if isinstance(item, str) else "" for item in samples]
    if any(not item for item in normalized_samples):
        raise ManifestError("samples must contain relative paths")

    normalized = {
        "schema_version": 1,
        "id": _require_string(data, "id"),
        "name": _require_string(data, "name"),
        "version": _require_string(data, "version"),
        "description": _require_string(data, "description"),
        "entrypoint": _require_string(data, "entrypoint"),
        "permissions": list(permissions),
        "commands": normalized_commands,
        "telemetry": TelemetryConfig.from_dict(data.get("telemetry", {})).to_dict(),
        "samples": normalized_samples,
    }
    if not _ID_RE.fullmatch(normalized["id"]):
        raise ManifestError("id must be lowercase kebab-case")
    if not _SEMVER_RE.fullmatch(normalized["version"]):
        raise ManifestError("version must use semantic versioning")
    entrypoint = _ENTRYPOINT_RE.fullmatch(normalized["entrypoint"])
    if not entrypoint:
        raise ManifestError("entrypoint must use module.py:factory syntax")
    _safe_relative_path(entrypoint.group(1), "entrypoint")
    return copy.deepcopy(normalized)


def load_manifest(path: str | os.PathLike[str]) -> PluginManifest:
    manifest_path = pathlib.Path(path)
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ManifestError(f"manifest not found: {manifest_path}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"manifest is not valid JSON: {manifest_path}: {exc}") from exc
    return PluginManifest.from_dict(raw)


_SENSITIVE_KEY_RE = re.compile(
    r"(?:password|passwd|secret|token|api[-_]?key|authorization|cookie|credential|email|phone|mobile|ssn)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d ()-]{7,}\d)(?!\d)")
_TOKEN_RE = re.compile(r"\b(?:sk|pk|tok)_[A-Za-z0-9_-]{8,}\b")
_CREDENTIAL_URL_RE = re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@", re.IGNORECASE)


def redact_text(value: str) -> str:
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", value)
    text = _PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = _TOKEN_RE.sub("[REDACTED_TOKEN]", text)
    text = _CREDENTIAL_URL_RE.sub(r"\1[REDACTED]@", text)
    return text


def redact_value(value: Any) -> Any:
    """Return a redacted copy of a JSON-like value without mutating the input."""

    if isinstance(value, Mapping):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _SENSITIVE_KEY_RE.search(key_text):
                if "email" in key_text.lower():
                    redacted[key_text] = "[REDACTED_EMAIL]"
                elif "phone" in key_text.lower() or "mobile" in key_text.lower():
                    redacted[key_text] = "[REDACTED_PHONE]"
                else:
                    redacted[key_text] = "[REDACTED]"
            else:
                redacted[key_text] = redact_value(item)
        return redacted
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def make_redacted_sample(value: Any) -> Any:
    """Create a shareable sample by recursively redacting sensitive fields."""

    return redact_value(value)


# Friendly alias for callers that prefer the shorter name.
redact_sensitive = make_redacted_sample


def example_manifest() -> dict[str, Any]:
    """Return a small, redacted manifest template for third-party authors."""

    return make_redacted_sample(
        {
            "schema_version": 1,
            "id": "example-research-plugin",
            "name": "Example Research Plugin",
            "version": "0.1.0",
            "description": "Template manifest; replace the sample command before use.",
            "entrypoint": "plugin.py:create_plugin",
            "permissions": [FILESYSTEM_READ, TELEMETRY_WRITE],
            "commands": [
                {
                    "name": "hello",
                    "description": "Return a deterministic greeting.",
                    "handler": "hello_command",
                    "permissions": [FILESYSTEM_READ],
                    "arguments": [],
                }
            ],
            "telemetry": {"enabled": True, "sink": "jsonl", "redact": True},
            "samples": ["samples/input.json"],
        }
    )


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class Telemetry:
    """Append-only redacted JSONL telemetry with an in-memory snapshot."""

    def __init__(
        self,
        path: str | os.PathLike[str] | None = None,
        *,
        plugin_id: str = "",
        enabled: bool = True,
        redact: bool = True,
    ) -> None:
        self.path = pathlib.Path(path) if path else None
        self.plugin_id = plugin_id
        self.enabled = enabled
        self.redact = redact
        self.events: list[dict[str, Any]] = []
        if self.enabled and self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise TelemetryError(f"cannot create telemetry directory: {self.path.parent}") from exc

    def event(
        self,
        name: str,
        *,
        command: str | None = None,
        status: str | None = None,
        duration_ms: float | None = None,
        **fields: Any,
    ) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        row: dict[str, Any] = {
            "timestamp": _utc_now(),
            "plugin_id": self.plugin_id,
            "event": name,
        }
        if command is not None:
            row["command"] = command
        if status is not None:
            row["status"] = status
        if duration_ms is not None:
            row["duration_ms"] = round(float(duration_ms), 3)
        if fields:
            row["data"] = redact_value(fields) if self.redact else fields
        self.events.append(row)
        if self.path:
            try:
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            except OSError as exc:
                raise TelemetryError(f"cannot write telemetry: {self.path}") from exc
        return row

    @contextmanager
    def span(self, command: str) -> Iterator["TelemetrySpan"]:
        span = TelemetrySpan(self, command)
        with span:
            yield span

    def snapshot(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "enabled": self.enabled,
            "path": str(self.path) if self.path else None,
            "event_count": len(self.events),
            "events": copy.deepcopy(self.events),
        }


class TelemetrySpan:
    def __init__(self, telemetry: Telemetry, command: str) -> None:
        self.telemetry = telemetry
        self.command = command
        self.started = time.monotonic()
        self.status = "running"

    def __enter__(self) -> "TelemetrySpan":
        self.telemetry.event("command_started", command=self.command, status=self.status)
        return self

    def event(self, name: str, **fields: Any) -> dict[str, Any] | None:
        return self.telemetry.event(name, command=self.command, **fields)

    def set_status(self, status: str) -> None:
        self.status = status

    def __exit__(self, exc_type, exc, tb) -> None:
        status = "error" if exc_type else self.status
        duration_ms = (time.monotonic() - self.started) * 1000
        fields: dict[str, Any] = {}
        if exc_type:
            fields["error_type"] = exc_type.__name__
        self.telemetry.event(
            "command_finished",
            command=self.command,
            status=status,
            duration_ms=duration_ms,
            **fields,
        )


CommandHandler = Callable[["CommandContext", Mapping[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class RegisteredCommand:
    spec: CommandSpec
    handler: CommandHandler


class CommandRegistry:
    """Ordered registry for declarative command handlers."""

    def __init__(self) -> None:
        self._commands: dict[str, RegisteredCommand] = {}

    def register(self, spec: CommandSpec, handler: CommandHandler) -> RegisteredCommand:
        if not callable(handler):
            raise RegistrationError(f"handler for {spec.name} is not callable")
        if spec.name in self._commands:
            raise RegistrationError(f"command already registered: {spec.name}")
        registered = RegisteredCommand(spec=spec, handler=handler)
        self._commands[spec.name] = registered
        return registered

    def command(
        self,
        name: str,
        *,
        description: str,
        handler: str | None = None,
        permissions: Iterable[str] = (),
        arguments: Iterable[Mapping[str, Any] | CommandArgument] = (),
    ) -> Callable[[CommandHandler], CommandHandler]:
        spec = CommandSpec(
            name=name,
            description=description,
            handler=handler or name,
            permissions=tuple(permissions),
            arguments=_coerce_arguments(arguments),
        )

        def decorator(function: CommandHandler) -> CommandHandler:
            self.register(spec, function)
            return function

        return decorator

    def get(self, name: str) -> RegisteredCommand:
        try:
            return self._commands[name]
        except KeyError as exc:
            raise RegistrationError(f"unknown command: {name}") from exc

    def names(self) -> tuple[str, ...]:
        return tuple(self._commands)

    def __iter__(self) -> Iterator[RegisteredCommand]:
        return iter(self._commands.values())

    def __len__(self) -> int:
        return len(self._commands)


@dataclass
class CommandContext:
    plugin_id: str
    command: str
    output_dir: pathlib.Path | None
    telemetry: Telemetry
    permissions: frozenset[str]
    plugin_dir: pathlib.Path | None
    args: Mapping[str, Any]


class Plugin:
    """Runtime object that binds a manifest to registered command handlers."""

    def __init__(
        self,
        manifest: PluginManifest | Mapping[str, Any],
        *,
        registry: CommandRegistry | None = None,
        plugin_dir: str | os.PathLike[str] | None = None,
    ) -> None:
        self.manifest = manifest if isinstance(manifest, PluginManifest) else PluginManifest.from_dict(manifest)
        self.registry = registry or CommandRegistry()
        self.plugin_dir = pathlib.Path(plugin_dir).resolve() if plugin_dir else None

    def command(
        self,
        name: str,
        *,
        description: str,
        handler: str | None = None,
        permissions: Iterable[str] = (),
        arguments: Iterable[Mapping[str, Any] | CommandArgument] = (),
    ) -> Callable[[CommandHandler], CommandHandler]:
        return self.registry.command(
            name,
            description=description,
            handler=handler,
            permissions=permissions,
            arguments=arguments,
        )

    def execute(
        self,
        name: str,
        args: Mapping[str, Any] | None = None,
        *,
        output_dir: str | os.PathLike[str] | None = None,
        telemetry_path: str | os.PathLike[str] | None = None,
        granted_permissions: Iterable[str] | None = None,
    ) -> dict[str, Any]:
        registered = self.registry.get(name)
        command_args = dict(args or {})
        grants = frozenset(self.manifest.permissions if granted_permissions is None else granted_permissions)
        missing = set(registered.spec.permissions) - grants
        if missing:
            raise PermissionDeniedError(
                f"command {name} requires permission(s): {', '.join(sorted(missing))}"
            )

        destination = pathlib.Path(output_dir).resolve() if output_dir else None
        if destination:
            destination.mkdir(parents=True, exist_ok=True)
        log_path = pathlib.Path(telemetry_path) if telemetry_path else (destination / "telemetry.jsonl" if destination else None)
        telemetry_enabled = self.manifest.telemetry.enabled and self.manifest.telemetry.sink != "none"
        if granted_permissions is not None and TELEMETRY_WRITE not in grants:
            telemetry_enabled = False
        telemetry = Telemetry(
            log_path,
            plugin_id=self.manifest.id,
            enabled=telemetry_enabled,
            redact=self.manifest.telemetry.redact,
        )
        context = CommandContext(
            plugin_id=self.manifest.id,
            command=name,
            output_dir=destination,
            telemetry=telemetry,
            permissions=grants,
            plugin_dir=self.plugin_dir,
            args=command_args,
        )
        with telemetry.span(name) as span:
            result = registered.handler(context, command_args)
            if not isinstance(result, dict):
                raise TypeError(f"command {name} must return a dictionary")
            result = copy.deepcopy(result)
            result.setdefault("plugin_id", self.manifest.id)
            result.setdefault("command", name)
            result.setdefault("status", "success")
            if result["status"] not in {"success", "partial", "failed"}:
                raise ValueError(f"command {name} returned invalid status: {result['status']}")
            result.setdefault("outputs", {})
            result.setdefault("metrics", {})
            span.set_status(result["status"])
            return result


def load_plugin(plugin_dir: str | os.PathLike[str]) -> Plugin:
    """Load a plugin factory declared by ``plugin.json`` without installing it."""

    directory = pathlib.Path(plugin_dir).resolve()
    manifest = load_manifest(directory / "plugin.json")
    module_rel, factory_name = _ENTRYPOINT_RE.fullmatch(manifest.entrypoint).groups()  # type: ignore[union-attr]
    module_path = directory / module_rel
    if not module_path.is_file():
        raise RegistrationError(f"entrypoint not found: {module_path}")
    module_name = f"champ_lab_plugin_{manifest.id.replace('-', '_')}_{hashlib.sha256(str(directory).encode('utf-8')).hexdigest()[:12]}"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RegistrationError(f"cannot load entrypoint: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    factory = getattr(module, factory_name, None)
    if factory is not None:
        if not callable(factory):
            raise RegistrationError(f"entrypoint factory is not callable: {manifest.entrypoint}")
        plugin = factory(manifest=manifest, plugin_dir=directory)
    else:
        register = getattr(module, "register_commands", None)
        if register is None:
            raise RegistrationError(f"entrypoint factory not found: {manifest.entrypoint}")
        plugin = Plugin(manifest, plugin_dir=directory)
        register(plugin)
    if not isinstance(plugin, Plugin):
        raise RegistrationError("plugin factory must return a Plugin instance")
    if plugin.manifest.id != manifest.id:
        raise RegistrationError("plugin factory returned a manifest with a different id")
    missing = set(manifest_command.name for manifest_command in manifest.commands) - set(plugin.registry.names())
    if missing:
        raise RegistrationError(f"plugin did not register manifest command(s): {', '.join(sorted(missing))}")
    return plugin


def _add_cli_arguments(parser: argparse.ArgumentParser, arguments: Sequence[CommandArgument]) -> None:
    for argument in arguments:
        kwargs: dict[str, Any] = {"help": argument.help, "default": argument.default}
        if argument.type == "boolean":
            kwargs["action"] = "store_true"
            kwargs["default"] = bool(argument.default)
        else:
            kwargs["required"] = argument.required
            if argument.type == "integer":
                kwargs["type"] = int
            elif argument.type == "number":
                kwargs["type"] = float
            else:
                kwargs["type"] = str
            if argument.choices is not None:
                kwargs["choices"] = argument.choices
        parser.add_argument(f"--{argument.name}", **kwargs)


def cli_main(plugin: Plugin, argv: Sequence[str] | None = None) -> int:
    """Run a plugin from the command line using its declarative manifest."""

    parser = argparse.ArgumentParser(prog=plugin.manifest.id, description=plugin.manifest.description)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for registered in plugin.registry:
        command_parser = subparsers.add_parser(registered.spec.name, help=registered.spec.description)
        _add_cli_arguments(command_parser, registered.spec.arguments)
        command_parser.add_argument("--output-dir", default="output", help="Directory for artifacts and telemetry.")
        command_parser.add_argument("--telemetry", default="", help="Optional telemetry JSONL path.")
        command_parser.add_argument(
            "--grant",
            action="append",
            default=None,
            help="Grant a declared permission; repeat to grant several. Defaults to manifest permissions.",
        )
    args = parser.parse_args(argv)
    registered = plugin.registry.get(args.command)
    command_args = {argument.name: getattr(args, argument.name) for argument in registered.spec.arguments}
    grants = set(args.grant) if args.grant else None
    if grants is not None:
        unknown = grants - set(plugin.manifest.permissions)
        if unknown:
            parser.error(f"unknown permission grant: {', '.join(sorted(unknown))}")
    try:
        result = plugin.execute(
            args.command,
            command_args,
            output_dir=args.output_dir,
            telemetry_path=args.telemetry or None,
            granted_permissions=grants,
        )
    except Exception as exc:
        payload = {
            "plugin_id": plugin.manifest.id,
            "command": args.command,
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


_PACKAGE_EXCLUDED_DIRS = frozenset({"__pycache__", ".pytest_cache", ".git", "output", "outputs", ".venv", "venv"})
_PACKAGE_EXCLUDED_FILES = frozenset({"telemetry.jsonl", ".DS_Store", "Thumbs.db"})


def package_plugin(source_dir: str | os.PathLike[str], output_path: str | os.PathLike[str]) -> pathlib.Path:
    """Create a deterministic plugin ZIP after validating its manifest."""

    source = pathlib.Path(source_dir).resolve()
    destination = pathlib.Path(output_path).resolve()
    if not source.is_dir():
        raise PackagingError(f"plugin directory not found: {source}")
    load_manifest(source / "plugin.json")
    if destination == source or source in destination.parents:
        raise PackagingError("output archive must be outside the plugin directory")
    if destination.suffix.lower() != ".zip":
        raise PackagingError("output archive must use a .zip extension")
    destination.parent.mkdir(parents=True, exist_ok=True)

    files: list[pathlib.Path] = []
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise PackagingError(f"symlinks are not allowed in plugin packages: {path}")
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        if any(part in _PACKAGE_EXCLUDED_DIRS for part in relative.parts):
            continue
        if path.name in _PACKAGE_EXCLUDED_FILES or path.suffix.lower() in {".pyc", ".pyo"}:
            continue
        files.append(path)

    fd, temporary_name = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp", dir=str(destination.parent))
    os.close(fd)
    temporary = pathlib.Path(temporary_name)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                relative = path.relative_to(source).as_posix()
                info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (path.stat().st_mode & 0xFFFF) << 16
                archive.writestr(info, path.read_bytes())
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def verify_plugin_package(package_path: str | os.PathLike[str]) -> dict[str, Any]:
    """Verify ZIP safety and return its normalized manifest and file list."""

    path = pathlib.Path(package_path)
    if not path.is_file():
        raise PackagingError(f"package not found: {path}")
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise PackagingError("package contains duplicate file names")
            for name in names:
                normalized = name.replace("\\", "/")
                parts = pathlib.PurePosixPath(normalized).parts
                if normalized.startswith("/") or any(part in {"", ".", ".."} for part in parts):
                    raise PackagingError(f"package contains an unsafe path: {name}")
            if "plugin.json" not in names:
                raise PackagingError("package is missing plugin.json")
            manifest = validate_manifest(json.loads(archive.read("plugin.json").decode("utf-8")))
    except PackagingError:
        raise
    except (OSError, zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise PackagingError(f"invalid plugin package: {path}: {exc}") from exc
    return {"manifest": manifest, "files": sorted(names)}


__all__ = [
    "SDK_VERSION",
    "FILESYSTEM_READ",
    "FILESYSTEM_WRITE",
    "NETWORK_READ",
    "NETWORK_WRITE",
    "TELEMETRY_WRITE",
    "CLIPBOARD_READ",
    "PROCESS_EXECUTE",
    "KNOWN_PERMISSIONS",
    "PluginSDKError",
    "ManifestError",
    "RegistrationError",
    "PermissionDeniedError",
    "TelemetryError",
    "PackagingError",
    "CommandArgument",
    "CommandSpec",
    "TelemetryConfig",
    "PluginManifest",
    "validate_manifest",
    "load_manifest",
    "redact_text",
    "redact_value",
    "make_redacted_sample",
    "redact_sensitive",
    "example_manifest",
    "Telemetry",
    "TelemetrySpan",
    "RegisteredCommand",
    "CommandRegistry",
    "CommandContext",
    "Plugin",
    "load_plugin",
    "cli_main",
    "package_plugin",
    "verify_plugin_package",
]
