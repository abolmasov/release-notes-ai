"""Commits -> per-commit notes (batched LLM calls) -> verified -> highlights."""
from __future__ import annotations

from .heuristics import classify
from .llm import LLMError, StructuredLLM
from .models import BatchAnalysis, Commit, CommitNote, Highlights, ReleaseNotes

CLASSIFY_SYSTEM = """You write release notes for a software project.
For every commit you are given, return exactly one note with the same sha.
- category: what the change is, judged from the diff, not just the commit message.
- breaking: true only if existing users must change code, config, or data to upgrade.
- user_facing: true if someone using the software (not developing it) would notice.
- summary: one plain sentence for end users. No sha, no file paths, no internal jargon.
- risk / risk_reason: how likely this change is to cause a regression in production, and why,
  grounded in what the diff touches (data migrations, auth, public API, config defaults).
If a diff excerpt is marked TRUNCATED, judge from what is shown and say so in risk_reason when it matters."""

HIGHLIGHTS_SYSTEM = """You write the top section of release notes.
Given categorized change notes, produce: a one-line headline, up to 5 highlights users
care about most, and upgrade notes covering every breaking change (empty if none).
Only use facts present in the notes."""


def _commit_block(c: Commit) -> str:
    truncated = " (TRUNCATED)" if c.diff_truncated else ""
    return (
        f"sha: {c.sha}\nsubject: {c.subject}\nbody: {c.body or '-'}\n"
        f"files ({c.insertions}+/{c.deletions}-): {', '.join(c.files[:30]) or '-'}\n"
        f"diff excerpt{truncated}:\n{c.diff_excerpt}\n"
    )


def analyze(commits: list[Commit], llm: StructuredLLM, version: str = "Unreleased", batch_size: int = 15) -> ReleaseNotes:
    by_sha = {c.sha: c for c in commits}
    notes: dict[str, CommitNote] = {}
    issues: list[str] = []

    for i in range(0, len(commits), batch_size):
        batch = commits[i : i + batch_size]
        prompt = "Commits:\n\n" + "\n---\n".join(_commit_block(c) for c in batch)
        try:
            result = llm.generate(system=CLASSIFY_SYSTEM, prompt=prompt, schema=BatchAnalysis)
        except LLMError as exc:
            issues.append(f"batch {i // batch_size + 1}: model call failed ({exc}); used heuristic classifier")
            result = BatchAnalysis(notes=[])

        # Guardrail: the model must return exactly one note per input commit.
        expected = {c.sha for c in batch}
        for note in result.notes:
            if note.sha not in expected:
                issues.append(f"dropped note for unknown sha {note.sha[:10]} (not in this batch)")
            elif note.sha in notes:
                issues.append(f"dropped duplicate note for {note.sha[:10]}")
            else:
                notes[note.sha] = note
        for c in batch:
            if c.sha not in notes:
                if result.notes:
                    issues.append(f"model skipped {c.sha[:10]}; used heuristic classifier")
                notes[c.sha] = classify(c)

    ordered = [notes[c.sha] for c in commits]
    summary_lines = [
        f"- [{n.category}]{' [BREAKING]' if n.breaking else ''} {n.summary}"
        for n in ordered
        if n.user_facing or n.breaking
    ]
    if summary_lines:
        try:
            hl = llm.generate(system=HIGHLIGHTS_SYSTEM, prompt="\n".join(summary_lines), schema=Highlights)
        except LLMError as exc:
            issues.append(f"highlights call failed ({exc})")
            hl = Highlights(headline="", highlights=[], upgrade_notes=[])
    else:
        hl = Highlights(headline="Maintenance release", highlights=[], upgrade_notes=[])

    if any(n.breaking for n in ordered) and not hl.upgrade_notes:
        issues.append("breaking changes present but no upgrade notes were produced; review before publishing")

    return ReleaseNotes(version, hl.headline, hl.highlights, hl.upgrade_notes, ordered, by_sha, issues)
