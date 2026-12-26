"""Who may change which file. A green test run only means something if dev had no hand in what "green" is."""
from __future__ import annotations

import configparser
import json
import re
import tomllib
from collections.abc import Iterable, Sequence
from fnmatch import translate
from pathlib import PurePosixPath
from typing import Any

# Nobody changes these during a run. `python -m pytest` looks in the current folder first, and so does cmd.exe, so a
# file with the name of a test tool would run instead of it.
PROTECTED_GLOBS = (
    "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini",
    "jest.config.*", "vitest.config.*", "vitest.workspace.*", "playwright.config.*", ".mocharc.*",
    "pytest.py", "pytest/*", "_pytest/*", "pluggy.py", "pluggy/*", "iniconfig.py", "iniconfig/*",
    "unittest.py", "unittest/*", "sitecustomize.py", "usercustomize.py", "*.dist-info/*", "*.egg-info/*",
    *(f"{tool}.{end}" for tool in ("python", "pytest", "node", "npm", "npx", "jest", "vitest", "mocha")
      for end in ("exe", "com", "bat", "cmd")),
)
# Dev may need to change these, but they can influence the tests, so the reviewer and the user are told.
NOTABLE_GLOBS = (
    "pyproject.toml", "setup.cfg", "package.json", ".npmrc", "Makefile", "justfile", "noxfile.py",
    "vite.config.*", "babel.config.*", ".babelrc*",
)


class Ownership:
    def __init__(self, test_globs: Sequence[str], test_cmd: str) -> None:
        self._test = _matcher(test_globs)
        self._protected = _matcher(_anywhere(PROTECTED_GLOBS))
        self._notable = _matcher(_anywhere(NOTABLE_GLOBS))
        self._command = {word.strip("\"'").replace("\\", "/").removeprefix("./") for word in test_cmd.split()}

    def is_test(self, path: str) -> bool:
        return bool(self._test.match(path))

    def is_guarded(self, path: str) -> bool:
        """Dev may not change it."""
        return self.is_test(path) or bool(self._protected.match(path))

    def owns(self, role: str, path: str) -> bool:
        """Test files belong to the tester, test configuration to nobody, everything else to the developer."""
        return not self._protected.match(path) and self.is_test(path) == (role == "test")

    def is_notable(self, path: str) -> bool:
        return bool(self._notable.match(path)) or (path in self._command and not self.is_test(path))

    def test_settings(self, path: str, text: str | None) -> Any:
        """The part of a mixed file that configures the tests, to compare before and after."""
        name = PurePosixPath(path).name.lower()
        if text is None or name not in ("pyproject.toml", "setup.cfg", "package.json"):
            return {}
        try:
            if name == "pyproject.toml":
                tool = tomllib.loads(text).get("tool", {})
                return {k: v for k, v in tool.items() if k in ("pytest", "tox")}
            if name == "setup.cfg":
                cfg = configparser.RawConfigParser(strict=False)
                cfg.read_string(text)
                return {s: dict(cfg[s]) for s in cfg.sections() if s in ("tool:pytest", "pytest")}
            data = json.loads(text)
            found = {k: data[k] for k in ("jest", "vitest", "mocha", "ava") if k in data}
            scripts = {k: v for k, v in data.get("scripts", {}).items() if "test" in k or k in self._command}
            return found | ({"scripts": scripts} if scripts else {})
        except (ValueError, configparser.Error, AttributeError):
            return {"unreadable": text}  # equal only if it did not change


def _anywhere(globs: Iterable[str]) -> list[str]:
    return [g for glob in globs for g in (glob, f"*/{glob}")]


def _matcher(globs: Iterable[str]) -> re.Pattern[str]:
    # Windows and macOS do not tell PYTEST.INI from pytest.ini, so neither do we.
    return re.compile("|".join(translate(g.replace("\\", "/")) for g in globs), re.IGNORECASE)
