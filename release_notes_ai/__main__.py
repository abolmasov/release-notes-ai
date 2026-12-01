from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from .git_source import collect_commits
from .heuristics import OfflineLLM
from .llm import ClaudeLLM
from .pipeline import analyze
from .render import to_markdown


def _default_range(repo: Path) -> str:
    try:
        tag = subprocess.run(
            ["git", "-C", str(repo), "describe", "--tags", "--abbrev=0"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        return f"{tag}..HEAD"
    except subprocess.CalledProcessError:
        return "HEAD"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="release-notes-ai", description="Generate reviewed release notes from git history.")
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--range", dest="rev_range", help="git revision range, e.g. v1.2.0..HEAD (default: last tag..HEAD)")
    p.add_argument("--version", default="Unreleased")
    p.add_argument("--offline", action="store_true", help="use the deterministic classifier instead of Claude")
    p.add_argument("--internal", action="store_true", help="include docs/refactor/test/build changes")
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)

    commits = collect_commits(args.repo, args.rev_range or _default_range(args.repo))
    if not commits:
        print("No commits in range.", file=sys.stderr)
        return 1
    llm = OfflineLLM(commits) if args.offline else ClaudeLLM()
    md = to_markdown(analyze(commits, llm, version=args.version), include_internal=args.internal)
    if args.out:
        args.out.write_text(md, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
