"""Who plays each role, from config.toml in the data folder and from --profile and --set.

    default_profile = "careful"

    [profiles.careful.roles]
    reviewer = { agent = "claude", model = "opus", effort = "high" }
    [profiles.careful.instructions]
    dev = "Follow the naming already used in the repository."

A role that is left out keeps its default. A model or effort that is left out comes from [agents.<name>].
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from agentflow.config import DEFAULT_ROLES, EFFORTS, ROLES, ConfigError, RoleSpec
from agentflow.paths import config_file
from agentflow.settings import Settings, known, load_settings, table

FIELDS = ("agent", "model", "effort", "instructions")


def load_roles(profile: str | None, overrides: Sequence[str], settings: Settings | None = None) -> dict[str, RoleSpec]:
    settings = settings or load_settings()
    roles = _override(_from_profile(profile, settings), overrides)
    for role, spec in roles.items():
        agent = getattr(settings.agents, spec.agent, None)  # an unknown agent is refused in agents/registry.py
        if agent:
            roles[role] = replace(spec, model=spec.model or agent.model, effort=spec.effort or agent.effort)
    return roles


def independence_warnings(roles: dict[str, RoleSpec]) -> list[str]:
    dev = roles["dev"]
    return [f"Warning: {role} and dev are the same agent and model, so the {role} is less likely to catch dev's mistakes."
            for role in ("tester", "reviewer") if (roles[role].agent, roles[role].model) == (dev.agent, dev.model)]


def _from_profile(name: str | None, settings: Settings) -> dict[str, RoleSpec]:
    name = name or settings.default_profile
    if name is None:
        return dict(DEFAULT_ROLES)
    profiles = settings.profiles
    if name not in profiles:
        raise ConfigError(f"there is no profile `{name}` in {config_file()} (profiles there: {', '.join(profiles) or 'none'})")
    where = f"profiles.{name}"
    profile = table(profiles[name], where, ("roles", "instructions"))
    roles = dict(DEFAULT_ROLES)
    for role, fields in table(profile.get("roles", {}), f"{where}.roles", ROLES).items():
        fields = table(fields, f"{where}.roles.{role}", FIELDS[:3])
        # A model name means nothing to another agent, so a role is described anew, not mixed with its default.
        spec = RoleSpec(agent=roles[role].agent)
        roles[role] = replace(spec, **{k: _value(k, v, f"{where}.roles.{role}.{k}") for k, v in fields.items()})
    for role, text in table(profile.get("instructions", {}), f"{where}.instructions", ROLES).items():
        roles[role] = replace(roles[role], instructions=_value("instructions", text, f"{where}.instructions.{role}"))
    return roles


def _override(roles: dict[str, RoleSpec], overrides: Sequence[str]) -> dict[str, RoleSpec]:
    parsed = []
    for text in overrides:
        key, equals, value = text.partition("=")
        role, dot, field = key.strip().partition(".")
        if not equals or not dot:
            raise ConfigError(f"--set {text}: write it as role.field=value, for example dev.effort=max")
        known(role, ROLES, f"--set {text}")
        known(field, FIELDS, f"--set {text}")
        parsed.append((role, field, _value(field, value.strip(), f"--set {text}")))
    # The agent goes first: changing it drops the model and effort that were chosen for the old one.
    for role, field, value in sorted(parsed, key=lambda p: p[1] != "agent"):
        if field == "agent" and value != roles[role].agent:
            roles[role] = replace(roles[role], model=None, effort=None)
        roles[role] = replace(roles[role], **{field: value})
    return roles


def _value(field: str, value: Any, where: str) -> str | None:
    if not isinstance(value, str):
        raise ConfigError(f"{where} must be text in quotes")
    if field == "effort" and value:
        known(value, EFFORTS, where)
    if field == "agent" and not value:
        raise ConfigError(f"{where}: name an agent")
    return value if value or field == "instructions" else None  # empty means: back to the default
