"""Deterministic offline classifier.

Used for `--offline` runs and CI, and as the fallback for any commit the model
skips. It reads Conventional Commit prefixes and file paths only.
"""
from __future__ import annotations

import re

from .models import BatchAnalysis, Commit, CommitNote, Highlights, UpgradeNote

PREFIXES = {
    "feat": "feature", "fix": "fix", "perf": "performance", "sec": "security", "security": "security",
    "docs": "docs", "refactor": "refactor", "test": "test", "build": "build", "ci": "build", "chore": "chore",
}
CC = re.compile(r"^(?P<type>\w+)(\([^)]*\))?(?P<bang>!)?:\s*(?P<desc>.+)$")
RISKY_PATHS = ("migration", "schema", "auth", "security", "payment", "config", "infra", "deploy")


def classify(commit: Commit) -> CommitNote:
    match = CC.match(commit.subject)
    category = PREFIXES.get(match["type"].lower(), "chore") if match else _guess(commit)
    desc = match["desc"] if match else commit.subject
    breaking = bool(match and match["bang"]) or "BREAKING CHANGE" in commit.body
    risky = [p for p in commit.files if any(k in p.lower() for k in RISKY_PATHS)]
    churn = commit.insertions + commit.deletions
    if breaking or risky:
        risk, reason = "high", "breaking change" if breaking else f"touches {', '.join(risky[:3])}"
    elif churn > 300:
        risk, reason = "medium", f"large change ({churn} lines)"
    else:
        risk, reason = "low", "small, contained change"
    return CommitNote(
        sha=commit.sha, category=category, breaking=breaking,
        user_facing=category in ("feature", "fix", "performance", "security") or breaking,
        summary=desc[:1].upper() + desc[1:], risk=risk, risk_reason=reason,
    )


def _guess(commit: Commit) -> str:
    text = commit.subject.lower()
    if commit.files and all(f.lower().endswith((".md", ".rst", ".txt")) for f in commit.files):
        return "docs"
    if commit.files and all("test" in f.lower() for f in commit.files):
        return "test"
    for word, cat in (("fix", "fix"), ("bug", "fix"), ("add", "feature"), ("support", "feature"),
                      ("faster", "performance"), ("speed", "performance"), ("cve", "security")):
        if word in text:
            return cat
    return "chore"


class OfflineLLM:
    """Implements the StructuredLLM protocol without any network calls."""

    def __init__(self, commits: list[Commit]):
        self._commits = {c.sha: c for c in commits}

    def generate(self, *, system: str, prompt: str, schema):
        if schema is BatchAnalysis:
            shas = re.findall(r"^sha: ([0-9a-f]{40})$", prompt, flags=re.M)
            return BatchAnalysis(notes=[classify(self._commits[s]) for s in shas])
        if schema is Highlights:
            notes = [
                (match["category"], match["sha"], match["summary"])
                for line in prompt.splitlines()
                if (match := re.fullmatch(
                    r"- \[(?P<category>\w+)\](?: \[BREAKING\] (?P<sha>[0-9a-f]{40}):)? (?P<summary>.*)",
                    line,
                ))
            ]
            highlights = [summary for category, _, summary in notes if category in ("feature", "fix")]
            return Highlights(
                headline=f"{len(highlights)} user-facing changes",
                highlights=highlights[:5],
                upgrade_notes=[
                    UpgradeNote(sha=sha, instruction=summary)
                    for _, sha, summary in notes
                    if sha is not None
                ],
            )
        raise TypeError(f"OfflineLLM cannot produce {schema.__name__}")
