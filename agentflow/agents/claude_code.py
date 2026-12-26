"""Claude Code adapter. Claude and DeepSeek both run in it, with a different environment."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentflow.agents.base import AgentError, Emit, describe_tool, flat_text, stream_json, structured
from agentflow.config import ConfigError
from agentflow.process import clean_env


@dataclass
class ClaudeCodeAgent:
    """`claude -p`. With a different `env` the same harness drives DeepSeek."""

    name: str
    tools: list[str]
    allowed: list[str]
    env: dict[str, str]
    timeout: float = 1800
    model: str | None = None
    effort: str | None = None
    note: str = ""
    command: tuple[str, ...] = ("claude",)

    def run(self, prompt: str, cwd: Path, schema: dict[str, Any] | None, emit: Emit) -> dict[str, Any]:
        cmd = [
            *self.command, "-p", "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
            "--restricted",  # file tools stay inside cwd, and the user's own settings and hooks are not used (SEC-3)
            "--no-session-persistence",  # sessions would pile up in ~/.claude, often on a small drive C
            "--permission-mode", "dontAsk", "--permission-prompts", "none",
            "--tools", ",".join(self.tools), "--allowedTools", ",".join(self.allowed),
        ]
        if schema:
            cmd += ["--json-schema", json.dumps(schema)]
        if self.model:
            cmd += ["--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        result: dict[str, Any] = {}
        models: list[str] = []

        def on_event(event: dict[str, Any]) -> None:
            kind = event.get("type")
            if kind == "result":
                result.clear()
                result.update(event)
            message = event.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if kind == "assistant" and isinstance(message, dict) and message.get("model"):
                models.append(str(message["model"]))
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if kind == "assistant" and block.get("type") == "text" and str(block.get("text", "")).strip():
                    emit("text", str(block["text"]))
                elif block.get("type") == "tool_use" and block.get("name") != "StructuredOutput":
                    emit("tool", describe_tool(str(block.get("name")), block.get("input"), cwd))
                elif block.get("type") == "tool_result" and block.get("is_error"):
                    emit("error", flat_text(block.get("content")))

        tail = stream_json(cmd, cwd, self.env, self.timeout, on_event, stdin=prompt)
        if not result:
            raise AgentError(f"{self.name}: no result, {tail}")
        if result.get("is_error"):  # subtype can still say "success" here
            raise AgentError(f"{self.name}: {str(result.get('result') or result.get('subtype'))[:600]}")
        reply = structured(self.name, result, schema) if schema else {"text": str(result.get("result", ""))}
        return reply | {"_usage": result.get("usage"), "_model": models[-1] if models else None}


def claude_env() -> dict[str, str]:
    """Claude plan login by default; no API key needed.

    CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`) is the plan login for containers.
    ANTHROPIC_API_KEY is ignored unless AGENTFLOW_USE_API_KEY=1, so a stray key never bills you.
    """
    names = ["CLAUDE_CODE_OAUTH_TOKEN"]
    if os.environ.get("AGENTFLOW_USE_API_KEY") == "1":
        names = ["ANTHROPIC_API_KEY"]
    return clean_env(**{n: os.environ[n] for n in names if os.environ.get(n)})


def claude_effort(model: str | None, effort: str | None) -> tuple[str | None, str]:
    """Returns (level really used, why it differs). https://code.claude.com/docs/en/model-config"""
    name = model or ""
    if effort and re.search(r"claude-3|(opus|sonnet)-4-([0-5](?!\d)|\d{8})|haiku-4", name):
        return None, f"{name} has no effort levels"
    if effort == "xhigh" and re.search(r"(opus|sonnet)-4-6", name):
        return "high", f"{name} has no xhigh"
    return effort, ""


def deepseek_effort(effort: str | None) -> tuple[str | None, str]:
    """https://api-docs.deepseek.com/api/create-message/"""
    if effort in ("medium", "xhigh"):
        return "high", f"DeepSeek has low, high and max, and treats {effort} as high"
    return effort, ""


def deepseek_model(model: str | None) -> str:
    return model or os.environ.get("DEEPSEEK_MODEL") or "deepseek-flash[1m]"


def deepseek_env(model: str, helper_model: str = "deepseek-flash", base_url: str | None = None) -> dict[str, str]:
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise ConfigError("DeepSeek needs an API key: put DEEPSEEK_API_KEY=... in the .env file next to agentflow.py")
    return clean_env(
        ANTHROPIC_BASE_URL=base_url or os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com/anthropic",
        ANTHROPIC_AUTH_TOKEN=key,
        ANTHROPIC_MODEL=model,
        ANTHROPIC_DEFAULT_OPUS_MODEL=model,
        ANTHROPIC_DEFAULT_SONNET_MODEL=model,
        ANTHROPIC_DEFAULT_HAIKU_MODEL=helper_model,
        CLAUDE_CODE_SUBAGENT_MODEL=helper_model,
    )
