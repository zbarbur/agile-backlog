"""BacklogItem Pydantic model and helpers for agile-backlog."""

import re
from datetime import date
from typing import Literal, get_args

from pydantic import BaseModel, Field, model_validator

# In board order. `built` (code finished, acceptance owed) and `accepted` are optional:
# a project that never uses them keeps the plain backlog → doing → done flow.
Status = Literal["backlog", "doing", "built", "accepted", "done"]
STATUSES: list[str] = list(get_args(Status))
OPTIONAL_STATUSES = ("built", "accepted")
COMPLETE_STATUSES = ("built", "accepted", "done")  # counts as finished in sprint progress
CLOSED_STATUSES = ("accepted", "done")  # nothing left to do: archived, listed in the Done view


def slugify(title: str) -> str:
    """Convert a title to a URL-friendly slug ID."""
    slug = title.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = slug.strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug


class BacklogItem(BaseModel):
    """A single backlog item."""

    id: str
    title: str
    status: Status = "backlog"
    priority: Literal["P0", "P1", "P2", "P3", "P4"]
    category: Literal["bug", "feature", "docs", "chore"]
    sprint_target: int | None = None
    created: date = Field(default_factory=date.today)
    updated: date = Field(default_factory=date.today)
    depends_on: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    goal: str = ""
    complexity: Literal["S", "M", "L"] | None = None
    technical_specs: list[str] = Field(default_factory=list)
    description: str = ""
    acceptance_criteria: list[str] = Field(default_factory=list)
    test_plan: list[str] = Field(default_factory=list)
    notes: str = ""
    phase: Literal["plan", "spec", "build", "review"] | None = None
    design_reviewed: bool = False
    code_reviewed: bool = False
    comments: list[dict] = Field(default_factory=list)
    images: list[dict] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def migrate_old_phases(cls, data):
        """Map old 8-value phase enum to new 3-value enum on load."""
        if isinstance(data, dict):
            old_phase = data.get("phase")
            if old_phase and old_phase not in ("plan", "spec", "build", "review"):
                phase_map = {
                    "scoping": "plan",
                    "spec-review": "spec",
                    "design": "plan",
                    "design-review": "plan",
                    "coding": "build",
                    "code-review": "review",
                    "testing": "review",
                }
                data["phase"] = phase_map.get(old_phase, "plan")
        return data

    @model_validator(mode="before")
    @classmethod
    def migrate_old_categories(cls, data: dict) -> dict:
        """Migrate old category values to the new 4-value enum."""
        if not isinstance(data, dict):
            return data
        cat = data.get("category", "")
        tags = list(data.get("tags", []))
        migration_map = {
            "infra": ("chore", "infra"),
            "tech-debt": ("chore", "tech-debt"),
            "security": ("feature", "security"),
        }
        if cat in migration_map:
            new_cat, tag = migration_map[cat]
            data["category"] = new_cat
            if tag not in tags:
                tags.append(tag)
            data["tags"] = tags
        elif cat not in ("bug", "feature", "docs", "chore"):
            data["category"] = "chore"
        return data

    @model_validator(mode="before")
    @classmethod
    def migrate_agent_notes_to_comments(cls, data: dict) -> dict:
        """Migrate old agent_notes field to comments."""
        if not isinstance(data, dict):
            return data
        if "agent_notes" in data and "comments" not in data:
            data["comments"] = data.pop("agent_notes")
        elif "agent_notes" in data:
            data.pop("agent_notes")
        return data

    def to_dict(self) -> dict:
        """Return dict with all fields, dates serialized to ISO strings."""
        data = self.model_dump()
        for key in ("created", "updated"):
            if isinstance(data.get(key), date):
                data[key] = data[key].isoformat()
        return data

    def to_yaml_dict(self) -> dict:
        """Serialize to dict for YAML output, excluding id (derived from filename)."""
        d = self.model_dump()
        d.pop("id")
        return d
