"""Who plays which role. To swap or add an agent, change this file only."""
from __future__ import annotations

from agentflow.agents.antigravity import AntigravityAgent
from agentflow.agents.base import Agent
from agentflow.agents.claude_code import ClaudeCodeAgent, claude_env, deepseek_env


def build_agents(test_cmd: str) -> dict[str, Agent]:
    read = ["Read", "Grep", "Glob"]
    claude = ClaudeCodeAgent("Claude", read, read, claude_env())
    dev = ClaudeCodeAgent(
        "DeepSeek", [*read, "Edit", "Write", "Bash"], [*read, "Edit", "Write", f"Bash({test_cmd} *)"], deepseek_env()
    )
    return {"planner": claude, "tester": AntigravityAgent(), "dev": dev, "reviewer": claude}
