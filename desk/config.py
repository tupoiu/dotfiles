"""Configuration: a YAML file deserialised into pydantic models.

Loaded once, by `__main__`, and passed down from there.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ENV_VAR = "DESK_CONFIG"
DEFAULT_CONFIG_PATH = "~/.config/desk.yaml"


class _Section(BaseModel):
    # A misspelt key is an error, not a setting that's silently ignored.
    model_config = ConfigDict(extra="forbid")


class Server(_Section):
    host: str = "127.0.0.1"
    port: int = 8787


class UrgencyHours(_Section):
    """How long a paper can be ignored before it's flagged. Only hours on Monday to Friday count."""

    important_after_hours: float = 24
    urgent_after_hours: float = 48


class Urgency(_Section):
    """One rule per type of time-sensitive paperwork."""

    pr_review: UrgencyHours = Field(default_factory=UrgencyHours)
    status_needs_input: UrgencyHours = Field(default_factory=UrgencyHours)


class PullRequests(_Section):
    """How often desk asks diffweb's HUD for the pull requests. Which repos, and how many, are
    the HUD's settings (`hud.repos` and `hud.limit` in diffweb's config)."""

    refresh_seconds: float = 120
    # How long each of the HUD's three answers gets. Longer than diffweb gives GitHub (20s by
    # default), since an answer can wait on more than one GitHub request.
    timeout_seconds: float = Field(default=60, gt=0)


# What herdr says of the agent in a pane. `idle` and `done` both mean it's ready for input (`done`:
# it finished and Peter hasn't looked at its pane since). `working`: it's in a turn. `blocked`: it's
# showing an approval or a question. `unknown`: herdr can't tell, or the pane has no agent in it.
HerdrAgentStatus = Literal["idle", "done", "working", "blocked", "unknown"]


class ChoiceDelivery(_Section):
    """How a choice Peter presses, his kick, or his request to explain text he marked, is delivered to the agent."""

    # A line is typed into the agent's pane only while herdr reports one of these for the pane.
    # What's typed arrives as if Peter typed it, so the default is the two that mean the agent is
    # waiting for input: typed into a busy agent, a prompt or a shell, it could do something else.
    deliverable_agent_statuses: list[HerdrAgentStatus] = Field(default_factory=lambda: ["idle", "done"])
    # How long each herdr command gets to answer.
    herdr_timeout_seconds: float = Field(default=2, gt=0)


class DeskConfig(_Section):
    server: Server = Field(default_factory=Server)
    urgency: Urgency = Field(default_factory=Urgency)
    pull_requests: PullRequests = Field(default_factory=PullRequests)
    choice_delivery: ChoiceDelivery = Field(default_factory=ChoiceDelivery)
    # A working agent's status update is stale when it's older than this.
    stale_after_seconds: float = 120
    db_path: str = "~/.local/state/desk/desk.db"
    # Where desk asks diffweb for the pull requests, and where "Open in diffweb" links go.
    # None: the address in diffweb's config.
    diffweb_url: str | None = None

    def url(self) -> str:
        return f"http://{self.server.host}:{self.server.port}"

    def resolved_db_path(self) -> Path:
        return Path(os.path.expanduser(self.db_path))


def config_path(path: str | os.PathLike[str] | None = None) -> Path:
    return Path(os.path.expanduser(path or os.environ.get(ENV_VAR) or DEFAULT_CONFIG_PATH))


def load_config(path: str | os.PathLike[str] | None = None, port: int | None = None) -> DeskConfig:
    """Load the config; an absent file means defaults. `port` overrides the file's."""
    resolved = config_path(path)
    raw = (yaml.safe_load(resolved.read_text()) or {}) if resolved.exists() else {}
    if not isinstance(raw, dict):
        raise ValueError(f"{resolved}: expected a YAML mapping, got {type(raw).__name__}")
    if port is not None:
        raw["server"] = {**(raw.get("server") or {}), "port": port}
    return DeskConfig.model_validate(raw)
