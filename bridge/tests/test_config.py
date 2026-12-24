"""Configuration: TOML file, environment variable, command line overrides."""

from __future__ import annotations

from pathlib import Path

import pytest
from mcp9x_bridge import proto
from mcp9x_bridge.config import (
    ENV_CONFIG,
    Config,
    ConfigError,
    load_config,
    parse_write_table,
    read_secret_file,
)

FULL = """
[guest]
host = "10.0.9.98"
port = 9801
secret = "file-secret"
connect_timeout = 2.5
request_timeout_ms = 7000

[bridge]
audit_log = "logs/audit.jsonl"

[write]
port = true
"""


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_full_file_is_loaded(tmp_path: Path) -> None:
    path = write(tmp_path / "bridge.toml", FULL)
    config = load_config(["--config", str(path)], env={})
    assert config.host == "10.0.9.98"
    assert config.port == 9801
    assert config.secret == b"file-secret"
    assert config.connect_timeout == 2.5
    assert config.request_timeout_ms == 7000
    assert config.write_classes == proto.W_GENERAL | proto.W_PORT
    assert config.write_class_names == ["W_PORT", "W_GENERAL"]
    assert config.audit_log == tmp_path / "logs" / "audit.jsonl"
    assert config.source == path


def test_defaults(tmp_path: Path) -> None:
    path = write(tmp_path / "bridge.toml", '[guest]\nhost = "h"\nsecret = "s"\n')
    config = load_config(["--config", str(path)], env={})
    assert config.port == proto.TCP_PORT == 9800
    assert config.connect_timeout == 5.0
    assert config.request_timeout_ms == proto.DEFAULT_TIMEOUT_MS
    assert config.write_classes == proto.W_GENERAL
    assert config.audit_log is None
    assert config.host_dir is None
    assert config.describe()["host_dir"] is None


def test_host_dir_is_relative_to_the_config_and_must_exist(tmp_path: Path) -> None:
    transfer = tmp_path.resolve() / "transfer"
    transfer.mkdir()
    (tmp_path / "link").symlink_to(transfer)
    (tmp_path / "file").write_bytes(b"")
    head = '[guest]\nhost = "h"\nsecret = "s"\n[bridge]\n'

    def load(value: str) -> Config:
        path = write(tmp_path / "bridge.toml", f"{head}host_dir = {value}\n")
        return load_config(["--config", str(path)], env={})

    config = load('"transfer"')
    assert config.host_dir == transfer
    assert config.describe()["host_dir"] == str(transfer)
    assert load(f'"{transfer}"').host_dir == transfer
    # The directory is kept as the path that its symbolic links lead to.
    assert load('"link"').host_dir == transfer
    with pytest.raises(
        ConfigError, match=r"bridge\.host_dir: .*absent: No such file or directory"
    ):
        load('"absent"')
    with pytest.raises(ConfigError, match=r"bridge\.host_dir: .* is not a directory"):
        load('"file"')
    # An empty value is not the directory of the configuration file.
    with pytest.raises(ConfigError, match=r"bridge\.host_dir is empty"):
        load('""')
    with pytest.raises(ConfigError, match=r"bridge\.host_dir must be of type str"):
        load("1")


def test_path_from_the_environment_variable(tmp_path: Path) -> None:
    path = write(tmp_path / "env.toml", FULL)
    config = load_config([], env={ENV_CONFIG: str(path)})
    assert config.host == "10.0.9.98"
    assert config.source == path


def test_config_option_wins_over_the_environment_variable(tmp_path: Path) -> None:
    by_env = write(tmp_path / "env.toml", FULL)
    by_option = write(tmp_path / "opt.toml", '[guest]\nhost = "other"\nsecret = "s"\n')
    config = load_config(["--config", str(by_option)], env={ENV_CONFIG: str(by_env)})
    assert config.host == "other"


def test_command_line_overrides_the_file(tmp_path: Path) -> None:
    path = write(tmp_path / "bridge.toml", FULL)
    secret_file = tmp_path / "secret.txt"
    secret_file.write_bytes(b"cli-secret\n")
    config = load_config(
        [
            "--config",
            str(path),
            "--host",
            "127.0.0.1",
            "--port",
            "29800",
            "--secret-file",
            str(secret_file),
        ],
        env={},
    )
    assert (config.host, config.port, config.secret) == (
        "127.0.0.1",
        29800,
        b"cli-secret",
    )
    assert config.request_timeout_ms == 7000


def test_command_line_alone_is_enough(tmp_path: Path) -> None:
    secret_file = tmp_path / "secret.txt"
    secret_file.write_bytes(b"s3cret")
    config = load_config(
        ["--host", "10.0.9.95", "--secret-file", str(secret_file)], env={}
    )
    assert (config.host, config.port, config.secret) == ("10.0.9.95", 9800, b"s3cret")
    assert config.source is None


def test_secret_file_of_the_config_is_relative_to_the_config(tmp_path: Path) -> None:
    (tmp_path / "secret.bin").write_bytes(b"\xbf\xf3\xb3ty\r\n")
    path = write(
        tmp_path / "bridge.toml", '[guest]\nhost = "h"\nsecret_file = "secret.bin"\n'
    )
    config = load_config(["--config", str(path)], env={})
    assert config.secret == b"\xbf\xf3\xb3ty"


def test_secret_string_is_encoded_as_utf8(tmp_path: Path) -> None:
    path = write(tmp_path / "bridge.toml", '[guest]\nhost = "h"\nsecret = "żółty"\n')
    config = load_config(["--config", str(path)], env={})
    # The fourth vector of tests/vectors/auth.txt has this secret.
    assert config.secret == bytes.fromhex("c5bcc3b3c5827479")


def test_secret_file_loses_one_line_end_only(tmp_path: Path) -> None:
    path = tmp_path / "secret"
    path.write_bytes(b"a b \n\n")
    assert read_secret_file(path) == b"a b \n"
    path.write_bytes(b"no line end")
    assert read_secret_file(path) == b"no line end"


def test_secret_is_not_in_repr_or_describe(tmp_path: Path) -> None:
    path = write(tmp_path / "bridge.toml", FULL)
    config = load_config(["--config", str(path)], env={})
    assert "file-secret" not in repr(config)
    assert "file-secret" not in str(config.describe())
    assert "secret" not in config.describe()
    assert config.describe()["host"] == "10.0.9.98"
    assert config.describe()["write_classes"] == ["W_PORT", "W_GENERAL"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('[guest]\nsecret = "s"\n', "no guest address"),
        ('[guest]\nhost = "h"\n', "no secret"),
        ('[guest]\nhost = "h"\nsecret = ""\n', "secret is empty"),
        ('[guest]\nhost = "h"\nsecret = "s"\nsecret_file = "f"\n', "only one of"),
        ('[guest]\nhost = "h"\nsecret = "s"\nport = 0\n', "outside 1..65535"),
        (
            '[guest]\nhost = "h"\nsecret = "s"\nport = "9800"\n',
            "guest.port must be of type int",
        ),
        (
            '[guest]\nhost = "h"\nsecret = "s"\nport = true\n',
            "guest.port must be of type int",
        ),
        ('[guest]\nhost = 5\nsecret = "s"\n', "guest.host must be of type str"),
        (
            '[guest]\nhost = "h"\nsecret = "s"\ntimeout = 5\n',
            r"unknown key in \[guest\]: timeout",
        ),
        ('[guest]\nhost = "h"\nsecret = "s"\nconnect_timeout = 0\n', "greater than 0"),
        (
            '[guest]\nhost = "h"\nsecret = "s"\nrequest_timeout_ms = 1.5\n',
            "must be of type int",
        ),
        (
            '[guest]\nhost = "h"\nsecret = "s"\n[server]\nx = 1\n',
            "unknown table: server",
        ),
        (
            '[guest]\nhost = "h"\nsecret = "s"\n[bridge]\nlog = "x"\n',
            r"unknown key in \[bridge\]",
        ),
        (
            '[guest]\nhost = "h"\nsecret = "s"\n[write]\ndisk = true\n',
            r"unknown key in \[write\]: disk",
        ),
        (
            '[guest]\nhost = "h"\nsecret = "s"\n[write]\nport = "yes"\n',
            r"write\.port must be true or false",
        ),
        (
            '[guest]\nhost = "h"\nsecret = "s"\n[bridge]\nwrite_classes = ["W_PORT"]\n',
            r"unknown key in \[bridge\]: write_classes",
        ),
        ('guest = "h"\n', r"\[guest\] must be a table"),
        ("[guest\n", "bridge.toml"),
    ],
)
def test_invalid_file_is_refused_with_a_message(
    tmp_path: Path, text: str, message: str
) -> None:
    path = write(tmp_path / "bridge.toml", text)
    with pytest.raises(ConfigError, match=message):
        load_config(["--config", str(path)], env={})


def test_error_message_does_not_show_the_secret(tmp_path: Path) -> None:
    path = write(
        tmp_path / "bridge.toml", '[guest]\nhost = "h"\nsecret = "hunter2"\nport = 0\n'
    )
    with pytest.raises(ConfigError) as caught:
        load_config(["--config", str(path)], env={})
    assert "hunter2" not in str(caught.value)


def test_missing_files_are_refused_with_a_message(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(["--config", str(tmp_path / "absent.toml")], env={})
    with pytest.raises(ConfigError, match="cannot read the secret file"):
        load_config(["--host", "h", "--secret-file", str(tmp_path / "absent")], env={})


def test_integer_connect_timeout_is_accepted(tmp_path: Path) -> None:
    path = write(
        tmp_path / "bridge.toml",
        '[guest]\nhost = "h"\nsecret = "s"\nconnect_timeout = 3\n',
    )
    config = load_config(["--config", str(path)], env={})
    assert config.connect_timeout == 3.0
    assert isinstance(config.connect_timeout, float)


def test_write_table_sets_and_clears_classes() -> None:
    assert parse_write_table({}) == proto.W_GENERAL
    assert parse_write_table({"general": False}) == 0
    assert parse_write_table({"port": True, "sector": True, "procmem": True}) == (
        proto.W_GENERAL | proto.W_PORT | proto.W_SECTOR | proto.W_PROCMEM
    )
    assert parse_write_table({"general": False, "procmem": True}) == proto.W_PROCMEM
    assert parse_write_table({"general": False, "physmem": True}) == proto.W_PHYSMEM
    assert parse_write_table({"port": False}) == proto.W_GENERAL
    with pytest.raises(ConfigError, match=r"write\.port must be true or false"):
        parse_write_table({"port": 1})


def test_write_table_in_the_file(tmp_path: Path) -> None:
    path = write(
        tmp_path / "bridge.toml",
        '[guest]\nhost = "h"\nsecret = "s"\n[write]\ngeneral = false\nsector = true\n',
    )
    config = load_config(["--config", str(path)], env={})
    assert config.write_classes == proto.W_SECTOR
    assert config.write_class_names == ["W_SECTOR"]


def test_config_can_be_built_directly() -> None:
    config = Config(host="h", secret=b"s")
    assert (config.port, config.write_classes) == (9800, proto.W_GENERAL)
