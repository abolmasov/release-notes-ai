"""Read commits straight from git. No GitHub API, no tokens."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .models import Commit

FIELD, RECORD = "\x1f", "\x1e"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, encoding="utf-8", errors="replace"
    ).stdout


def collect_commits(repo: Path, rev_range: str, diff_chars: int = 3000) -> list[Commit]:
    """Return non-merge commits in `rev_range`, oldest first.

    Each commit carries a diff excerpt capped at `diff_chars`; when the cap is
    hit `diff_truncated` is set so the prompt can say so explicitly.
    """
    fmt = FIELD.join(["%H", "%an", "%s", "%b"]) + RECORD
    raw = _git(repo, "log", "--no-merges", "--reverse", f"--format={fmt}", rev_range)
    commits: list[Commit] = []
    for record in filter(None, (r.strip("\n") for r in raw.split(RECORD))):
        sha, author, subject, body = (record.split(FIELD) + ["", "", "", ""])[:4]
        commit = Commit(sha=sha, author=author, subject=subject.strip(), body=body.strip())
        for line in _git(repo, "show", "--numstat", "--format=", sha).splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                added, removed, path = parts
                commit.files.append(path)
                commit.insertions += int(added) if added.isdigit() else 0
                commit.deletions += int(removed) if removed.isdigit() else 0
        diff = _git(repo, "show", "--format=", "--unified=1", sha)
        commit.diff_truncated = len(diff) > diff_chars
        commit.diff_excerpt = diff[:diff_chars]
        commits.append(commit)
    return commits
