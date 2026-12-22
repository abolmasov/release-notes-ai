from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict

Category = Literal["feature", "fix", "performance", "security", "docs", "refactor", "test", "build", "chore"]
Risk = Literal["low", "medium", "high"]


@dataclass
class Commit:
    sha: str
    author: str
    subject: str
    body: str
    files: list[str] = field(default_factory=list)
    insertions: int = 0
    deletions: int = 0
    diff_excerpt: str = ""
    diff_truncated: bool = False


class CommitNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sha: str
    category: Category
    breaking: bool
    user_facing: bool
    summary: str  # one sentence written for end users, not engineers
    risk: Risk
    risk_reason: str


class BatchAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: list[CommitNote]


class UpgradeNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sha: str
    instruction: str


class Highlights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str
    highlights: list[str]
    upgrade_notes: list[UpgradeNote]


@dataclass
class ReleaseNotes:
    version: str
    headline: str
    highlights: list[str]
    upgrade_notes: list[str]
    notes: list[CommitNote]
    commits: dict[str, Commit]
    issues: list[str]  # guardrail findings, surfaced in the output instead of hidden
