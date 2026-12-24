"""Configuration of the bridge: a TOML file plus command line overrides.

The file is named by --config or by the environment variable
MCP9X_BRIDGE_CONFIG. Layout, every key optional unless noted:

    [guest]
    host = "10.0.9.98"          # required here or as --host
    port = 9800
    secret = "..."              # or secret_file; one of them, or --secret-file
    secret_file = "secret.txt"  # relative to the directory of this file
    connect_timeout = 5.0       # seconds
    request_timeout_ms = 5000   # deadline sent with each request

    [write]                     # write classes enabled on the bridge
    general = true              # registry, file, process and window changes
    port = false                # writes to hardware ports
    physmem = false             # writes to physical memory (Full profile)
    sector = false              # sector writes and volume locks
    procmem = false             # writes into the memory of a process

    [bridge]
    audit_log = "audit.jsonl"   # relative to the directory of this file
    host_dir = "transfer"       # relative to the directory of this file

A tool that changes the guest is refused before its request is sent when
its class is false here or off on the daemon (MCP9X.INI, section [write]).

`host_dir` is the directory of the bridge host that the tools fs_upload
and fs_download work in: they read and write no file outside it, and a
relative `host_path` of a call is taken from it. The directory must
exist. Without the key the bridge refuses every call of the two tools.
Of its other tools only sys_info uses the key: it reports the directory.

`secret` is encoded as UTF-8. `secret_file` holds the bytes of the secret
as they are in the `Secret` value of MCP9X.INI; one line end at the end of
the file is not part of the secret.

The secret is not part of repr(Config) and of Config.describe().
"""

from __future__ import annotations

import argparse
import os
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .proto import (
    DEFAULT_TIMEOUT_MS,
    TCP_PORT,
    W_GENERAL,
    W_PHYSMEM,
    W_PORT,
    W_PROCMEM,
    W_SECTOR,
)
from .sysmsg import WRITE_CLASS_NAMES, names_of

ENV_CONFIG = "MCP9X_BRIDGE_CONFIG"

DEFAULT_CONNECT_TIMEOUT = 5.0
# PLAN.md section 6: registry, file and process changes are enabled by
# default; the hardware write classes are not.
DEFAULT_WRITE_CLASSES = W_GENERAL

_GUEST_KEYS = {
    "host",
    "port",
    "secret",
    "secret_file",
    "connect_timeout",
    "request_timeout_ms",
}
_BRIDGE_KEYS = {"audit_log", "host_dir"}
# Keys of the table [write] and their write classes.
WRITE_KEYS = {
    "general": W_GENERAL,
    "port": W_PORT,
    "physmem": W_PHYSMEM,
    "sector": W_SECTOR,
    "procmem": W_PROCMEM,
}


class ConfigError(ValueError):
    """The configuration is missing a value or holds an invalid one."""


@dataclass(frozen=True)
class Config:
    """Settings of one bridge process."""

    host: str
    port: int = TCP_PORT
    secret: bytes = field(default=b"", repr=False)
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT
    request_timeout_ms: int = DEFAULT_TIMEOUT_MS
    write_classes: int = DEFAULT_WRITE_CLASSES
    audit_log: Path | None = None
    host_dir: Path | None = None
    source: Path | None = None

    @property
    def write_class_names(self) -> list[str]:
        return names_of(self.write_classes, WRITE_CLASS_NAMES)

    def describe(self) -> dict[str, object]:
        """Returns the settings as a JSON-ready dict, without the secret."""
        return {
            "host": self.host,
            "port": self.port,
            "connect_timeout": self.connect_timeout,
            "request_timeout_ms": self.request_timeout_ms,
            "write_classes": self.write_class_names,
            "audit_log": None if self.audit_log is None else str(self.audit_log),
            "host_dir": None if self.host_dir is None else str(self.host_dir),
            "source": None if self.source is None else str(self.source),
        }


def parse_write_table(table: Mapping[str, object]) -> int:
    """Turns the table [write] into the W_* bitmap.

    A key that is absent keeps its default: `general` true, the others
    false.
    """
    bitmap = DEFAULT_WRITE_CLASSES
    for key, bit in WRITE_KEYS.items():
        value = table.get(key)
        if value is None:
            continue
        if not isinstance(value, bool):
            raise ConfigError(f"write.{key} must be true or false")
        bitmap = bitmap | bit if value else bitmap & ~bit
    return bitmap


def read_secret_file(path: Path) -> bytes:
    """Reads a secret; one trailing line end is not part of it."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConfigError(
            f"cannot read the secret file {path}: {exc.strerror}"
        ) from None
    if data.endswith(b"\n"):
        data = data[:-1]
        if data.endswith(b"\r"):
            data = data[:-1]
    return data


def _section(
    data: Mapping[str, object], name: str, keys: set[str]
) -> Mapping[str, object]:
    section = data.get(name, {})
    if not isinstance(section, dict):
        raise ConfigError(f"[{name}] must be a table")
    unknown = sorted(set(section) - keys)
    if unknown:
        raise ConfigError(f"unknown key in [{name}]: {', '.join(unknown)}")
    return section


def _typed(section: Mapping[str, object], table: str, key: str, kind: type) -> object:
    value = section.get(key)
    if value is None:
        return None
    # bool is a subclass of int; a boolean is not a number here.
    wrong = isinstance(value, bool) or not isinstance(value, kind)
    if kind is float and isinstance(value, int) and not isinstance(value, bool):
        wrong = False
    if wrong:
        raise ConfigError(f"{table}.{key} must be of type {kind.__name__}")
    return value


def _resolve(base: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else base / path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp9x-bridge",
        description=(
            "MCP server (stdio) in front of the MCP9X daemon of a Windows 9x guest."
        ),
    )
    parser.add_argument(
        "--config",
        metavar="FILE",
        help=f"TOML configuration file (default: the value of ${ENV_CONFIG})",
    )
    parser.add_argument("--host", help="address of the guest; overrides guest.host")
    parser.add_argument(
        "--port", type=int, help="TCP port of the daemon; overrides guest.port"
    )
    parser.add_argument(
        "--secret-file",
        metavar="FILE",
        help="file with the shared secret; overrides the secret of the config file",
    )
    return parser


def load_config(
    argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None
) -> Config:
    """Builds the configuration from the command line, the environment and the file.

    Raises ConfigError with a message for the operator.
    """
    args = build_parser().parse_args(argv)
    env = os.environ if env is None else env
    config_path = args.config or env.get(ENV_CONFIG) or None

    data: Mapping[str, object] = {}
    source: Path | None = None
    base = Path.cwd()
    if config_path:
        source = Path(config_path).expanduser()
        try:
            with source.open("rb") as handle:
                data = tomllib.load(handle)
        except OSError as exc:
            raise ConfigError(f"cannot read {source}: {exc.strerror}") from None
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{source}: {exc}") from None
        base = source.resolve().parent

    unknown = sorted(set(data) - {"guest", "bridge", "write"})
    if unknown:
        raise ConfigError(f"unknown table: {', '.join(unknown)}")
    guest = _section(data, "guest", _GUEST_KEYS)
    bridge = _section(data, "bridge", _BRIDGE_KEYS)
    write = _section(data, "write", set(WRITE_KEYS))

    host = args.host or _typed(guest, "guest", "host", str)
    if not host:
        raise ConfigError("no guest address: set guest.host or pass --host")
    port = args.port if args.port is not None else _typed(guest, "guest", "port", int)
    if port is None:
        port = TCP_PORT
    if not 0 < port < 65536:
        raise ConfigError(f"port {port} is outside 1..65535")

    secret_text = _typed(guest, "guest", "secret", str)
    secret_file = _typed(guest, "guest", "secret_file", str)
    if secret_text is not None and secret_file is not None:
        raise ConfigError("set only one of guest.secret and guest.secret_file")
    if args.secret_file:
        secret = read_secret_file(Path(args.secret_file).expanduser())
    elif secret_file is not None:
        secret = read_secret_file(_resolve(base, str(secret_file)))
    elif secret_text is not None:
        secret = str(secret_text).encode("utf-8")
    else:
        raise ConfigError(
            "no secret: set guest.secret or guest.secret_file, or pass --secret-file"
        )
    if not secret:
        raise ConfigError("the secret is empty")

    connect_timeout = _typed(guest, "guest", "connect_timeout", float)
    if connect_timeout is None:
        connect_timeout = DEFAULT_CONNECT_TIMEOUT
    request_timeout_ms = _typed(guest, "guest", "request_timeout_ms", int)
    if request_timeout_ms is None:
        request_timeout_ms = DEFAULT_TIMEOUT_MS
    if connect_timeout <= 0 or request_timeout_ms <= 0:
        raise ConfigError("the timeouts must be greater than 0")

    write_classes = parse_write_table(write)
    audit_log = _typed(bridge, "bridge", "audit_log", str)
    host_dir_text = _typed(bridge, "bridge", "host_dir", str)
    host_dir: Path | None = None
    if host_dir_text is not None:
        if not host_dir_text:
            raise ConfigError("bridge.host_dir is empty")
        named = _resolve(base, str(host_dir_text))
        try:
            # The transfer tools compare their paths with the directory in
            # this form.
            host_dir = named.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            reason = exc.strerror if isinstance(exc, OSError) else str(exc)
            raise ConfigError(f"bridge.host_dir: {named}: {reason}") from None
        if not host_dir.is_dir():
            raise ConfigError(f"bridge.host_dir: {host_dir} is not a directory")

    return Config(
        host=str(host),
        port=port,
        secret=secret,
        connect_timeout=float(connect_timeout),
        request_timeout_ms=request_timeout_ms,
        write_classes=write_classes,
        audit_log=None if audit_log is None else _resolve(base, str(audit_log)),
        host_dir=host_dir,
        source=source,
    )
