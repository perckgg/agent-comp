"""Keys from the .env file next to agentflow.py, so they need not be typed into every new window."""
from __future__ import annotations

import os

from agentflow.config import ConfigError
from agentflow.paths import env_file
from agentflow.process import SECRET_PREFIXES


def load_env_file() -> None:
    """A variable that is already set wins. Messages name the line, never what is on it: it may be a key."""
    path = env_file()
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot read {path}. Save it as UTF-8 text.") from exc
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, equals, value = line.removeprefix("export ").partition("=")
        name, value = name.strip(), value.strip()
        if not equals:
            raise ConfigError(f"{path}, line {number}: write it as NAME=value, for example DEEPSEEK_API_KEY=...")
        if not name.startswith(SECRET_PREFIXES):  # only these are kept away from the tests and the other agents
            raise ConfigError(f"{path}, line {number}: only names starting with {', '.join(SECRET_PREFIXES)} belong here")
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if value and not os.environ.get(name):
            os.environ[name] = value
