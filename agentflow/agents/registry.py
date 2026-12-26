"""Builds the agent for a role. A new agent is added here, and nowhere else outside its own file.

What an agent may do follows from the role, never from the agent or its model.
"""
from __future__ import annotations

from agentflow.agents.antigravity import AntigravityAgent, antigravity_effort
from agentflow.agents.base import Agent
from agentflow.agents.claude_code import (
    ClaudeCodeAgent, claude_effort, claude_env, deepseek_effort, deepseek_env, deepseek_model,
)
from agentflow.config import ROLES, ConfigError, RoleSpec
from agentflow.settings import AgentsSettings

# Antigravity has no read-only mode we have seen work, so it only gets the role that needs none (V8 in the spec).
PLAYS = {"claude": ROLES, "deepseek": ROLES, "antigravity": ("tester",)}


def build_agent(role: str, spec: RoleSpec, test_cmd: str, settings: AgentsSettings = AgentsSettings()) -> Agent:
    if spec.agent not in PLAYS:
        raise ConfigError(f"{role}: unknown agent `{spec.agent}`. Use one of: {', '.join(PLAYS)}")
    if role not in PLAYS[spec.agent]:
        raise ConfigError(f"{role}: {spec.agent} can only be {', '.join(PLAYS[spec.agent])}")
    if spec.agent == "antigravity":
        effort, note = antigravity_effort(spec.model, spec.effort)
        agy = settings.antigravity
        return AntigravityAgent(timeout=agy.timeout_minutes * 60, model=spec.model, effort=effort, note=note,
                                command=(agy.command,))
    tools, allowed = _permissions(role, test_cmd)
    command = (settings.claude.command,)
    if spec.agent == "deepseek":
        model = deepseek_model(spec.model)
        effort, note = deepseek_effort(spec.effort)
        env = deepseek_env(model, settings.deepseek.helper_model, settings.deepseek.base_url)
        return ClaudeCodeAgent("DeepSeek", tools, allowed, env, settings.deepseek.timeout_minutes * 60, model, effort, note, command)
    effort, note = claude_effort(spec.model, spec.effort)
    return ClaudeCodeAgent("Claude", tools, allowed, claude_env(), settings.claude.timeout_minutes * 60, spec.model, effort, note, command)


def build_agents(roles: dict[str, RoleSpec], test_cmd: str, settings: AgentsSettings = AgentsSettings()) -> dict[str, Agent]:
    return {role: build_agent(role, spec, test_cmd, settings) for role, spec in roles.items()}


def _permissions(role: str, test_cmd: str) -> tuple[list[str], list[str]]:
    """Returns (tools the agent sees, tools it may use without asking)."""
    read, write = ["Read", "Grep", "Glob"], ["Edit", "Write"]
    if role == "dev":
        return [*read, *write, "Bash"], [*read, *write, f"Bash({test_cmd} *)"]
    if role == "tester":
        return [*read, *write], [*read, *write]
    return read, read
