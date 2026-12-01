"""Create a small throwaway git repo with a realistic history for demos.

    python examples/make_demo_repo.py /tmp/demo-repo
    python -m release_notes_ai --repo /tmp/demo-repo --range v1.0.0..HEAD --version v1.1.0 --offline
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HISTORY = [
    ("README.md", "# Invoicer\n", "chore: initial commit", "v1.0.0"),
    ("invoicer/pdf.py", "def render(invoice): ...\n", "feat(pdf): render invoices as PDF", None),
    ("invoicer/tax.py", "RATE = 0.2\n", "fix: VAT was rounded per line instead of per invoice", None),
    ("invoicer/db/migrations/0007_currency.sql", "ALTER TABLE invoices ADD COLUMN currency CHAR(3) NOT NULL;\n",
     "feat!: invoices now require an explicit currency\n\nBREAKING CHANGE: existing rows need a backfill.", None),
    ("invoicer/auth/session.py", "TTL_MINUTES = 30\n", "security: shorten session lifetime to 30 minutes", None),
    ("invoicer/search.py", "INDEX = {}\n", "perf: cache customer search index", None),
    ("docs/api.md", "## API\n", "docs: document the /invoices endpoint", None),
    ("tests/test_tax.py", "def test_rate(): ...\n", "test: cover VAT rounding", None),
]


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def main(target: str) -> None:
    repo = Path(target)
    repo.mkdir(parents=True, exist_ok=False)
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "demo@example.com")
    git(repo, "config", "user.name", "Demo")
    for path, content, message, tag in HISTORY:
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", message)
        if tag:
            git(repo, "tag", tag)
    print(f"Demo repo ready at {repo}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo-repo")
