"""Antigravity CLI adapter."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentflow.agents.base import AgentError, Emit, describe_tool, flat_text, stream_json, structured
from agentflow.config import EFFORTS, ConfigError
from agentflow.process import clean_env


@dataclass
class AntigravityAgent:
    """`agy -p`. Needs one interactive `agy` sign-in first."""

    name: str = "Antigravity"
    timeout: float = 1800
    model: str | None = None
    effort: str | None = None
    note: str = ""
    command: tuple[str, ...] = ("agy",)

    def run(self, prompt: str, cwd: Path, schema: dict[str, Any] | None, emit: Emit) -> dict[str, Any]:
        cmd = [*self.command, "-p", prompt, "--output-format", "stream-json", "--mode", "accept-edits", "--sandbox"]
        if schema:
            cmd += ["--json-schema", json.dumps(schema)]
        if self.model:
            cmd += ["--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        result: dict[str, Any] = {}
        seen: set[Any] = set()
        text: list[str] = []

        def on_event(event: dict[str, Any]) -> None:
            if isinstance(event.get("result"), dict):
                result.update(event["result"])
            step = event.get("step_update")
            if not isinstance(step, dict):
                return
            if step.get("text_delta"):
                text.append(str(step["text_delta"]))
            if text and (step.get("state") == "DONE" or step.get("step_type") == "tool"):
                emit("text", "".join(text))
                text.clear()
            if step.get("step_type") == "tool":
                info = step.get("tool_info") if isinstance(step.get("tool_info"), dict) else {}
                assert isinstance(info, dict)
                if step.get("step_index") not in seen:
                    seen.add(step.get("step_index"))
                    emit("tool", describe_tool(str(step.get("tool_name")), info.get("parameters"), cwd))
                if info.get("error"):
                    emit("error", flat_text(info["error"]))

        tail = stream_json(cmd, cwd, clean_env(), self.timeout, on_event)
        if not result:
            raise AgentError(f"{self.name}: no result, {tail}")
        # The exit code is 0 even when a tool call was soft-denied, so the orchestrator
        # judges this agent by the files it changed, not by this status.
        for denied in result.get("denied_actions") or []:
            emit("error", f"permission denied: {flat_text(denied)}")
        if result.get("status") != "SUCCESS":
            raise AgentError(f"{self.name}: {result.get('status')}: {flat_text(result.get('error'))}")
        reply = structured(self.name, result, schema) if schema else {"text": str(result.get("response", ""))}
        return reply | {"_usage": result.get("usage")}


def antigravity_effort(model: str | None, effort: str | None) -> tuple[str | None, str]:
    """Returns (level to ask for, what is not certain). https://antigravity.google/docs/cli/headless.md"""
    if effort and model and model.endswith(tuple(f"-{level}" for level in EFFORTS)):
        raise ConfigError(f"the model `{model}` already names an effort level, so leave out effort `{effort}`")
    return effort, "which levels exist depends on the model" if effort else ""
