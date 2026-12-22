from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from release_notes_ai.git_source import collect_commits
from release_notes_ai.heuristics import OfflineLLM, classify
from release_notes_ai.llm import LLMError, strict_json_schema
from release_notes_ai.models import BatchAnalysis, Commit, CommitNote, Highlights, UpgradeNote
from release_notes_ai.pipeline import analyze
from release_notes_ai.render import to_markdown


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    history = [
        ("README.md", "hello", "docs: add readme"),
        ("app/export.py", "def export(): ...", "feat(export): add CSV export"),
        ("app/db/migrations/002.sql", "ALTER TABLE users DROP COLUMN legacy;", "feat!: drop legacy user column"),
        ("app/export.py", "def export(): return 1", "fix: export crashed on empty table"),
    ]
    for path, content, msg in history:
        f = tmp_path / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content)
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-q", "-m", msg)
    return tmp_path


def test_collects_commits_oldest_first(repo: Path) -> None:
    commits = collect_commits(repo, "HEAD")
    assert [c.subject for c in commits][0] == "docs: add readme"
    assert len(commits) == 4
    assert commits[2].files == ["app/db/migrations/002.sql"]


def test_heuristics_flag_breaking_and_risky(repo: Path) -> None:
    breaking = collect_commits(repo, "HEAD")[2]
    note = classify(breaking)
    assert note.breaking and note.risk == "high"


def test_offline_end_to_end_markdown(repo: Path) -> None:
    commits = collect_commits(repo, "HEAD")
    md = to_markdown(analyze(commits, OfflineLLM(commits), version="v1.0.0"))
    assert "# v1.0.0" in md
    assert "## New features" in md and "Add CSV export" in md
    assert "**(breaking)**" in md
    assert "## Upgrade notes" in md
    assert "## Reviewer checklist" in md
    assert "Add readme" not in md  # docs hidden unless --internal


class ScriptedLLM:
    """Returns a malformed batch: one unknown sha, one duplicate, one missing."""

    def __init__(self, commits):
        self.commits = commits

    def generate(self, *, system, prompt, schema):
        if schema is BatchAnalysis:
            first = classify(self.commits[0])
            ghost = first.model_copy(update={"sha": "f" * 40})
            return BatchAnalysis(notes=[first, first, ghost])
        return Highlights(headline="h", highlights=[], upgrade_notes=[])


def test_guardrail_repairs_model_output(repo: Path) -> None:
    commits = collect_commits(repo, "HEAD")
    rn = analyze(commits, ScriptedLLM(commits))
    assert [n.sha for n in rn.notes] == [c.sha for c in commits]
    joined = " ".join(rn.issues)
    assert "unknown sha" in joined and "duplicate" in joined and "skipped" in joined
    assert "no upgrade notes" in joined  # breaking commit present, highlights gave none


def test_checklist_flags_each_missing_upgrade_note() -> None:
    commits = [
        Commit(sha="a" * 40, author="Test", subject="feat!: require an explicit currency", body=""),
        Commit(sha="b" * 40, author="Test", subject="fix!: rename the export option", body=""),
    ]

    class PartialUpgradeLLM(OfflineLLM):
        def generate(self, *, system, prompt, schema):
            if schema is Highlights:
                assert all(f"[BREAKING] {commit.sha}:" in prompt for commit in commits)
                return Highlights(
                    headline="Breaking changes",
                    highlights=[],
                    upgrade_notes=[UpgradeNote(sha=commits[0].sha, instruction="Set currency explicitly.")],
                )
            return super().generate(system=system, prompt=prompt, schema=schema)

    rn = analyze(commits, PartialUpgradeLLM(commits))
    assert rn.upgrade_notes == ["Set currency explicitly."]
    assert rn.issues == ["missing upgrade note for breaking commit bbbbbbbbbb: Rename the export option"]
    md = to_markdown(rn)
    assert "## Generator warnings" in md
    assert "missing upgrade note for breaking commit bbbbbbbbbb" in md

    offline = analyze(commits, OfflineLLM(commits))
    assert offline.upgrade_notes == ["Require an explicit currency", "Rename the export option"]
    assert not offline.issues


def test_invalid_upgrade_notes_do_not_count_as_coverage() -> None:
    commits = [
        Commit(sha="a" * 40, author="Test", subject="feat!: rename the export option", body=""),
        Commit(sha="b" * 40, author="Test", subject="fix: format export", body=""),
    ]

    class InvalidUpgradeLLM(OfflineLLM):
        def generate(self, *, system, prompt, schema):
            if schema is Highlights:
                return Highlights(
                    headline="Export changes",
                    highlights=[],
                    upgrade_notes=[
                        UpgradeNote(sha=commits[0].sha, instruction="  "),
                        UpgradeNote(sha=commits[1].sha, instruction="Not a breaking change."),
                        UpgradeNote(sha="f" * 40, instruction="Unknown commit."),
                        UpgradeNote(sha=commits[0].sha, instruction="Use the new option."),
                        UpgradeNote(sha=commits[0].sha, instruction="Duplicate."),
                    ],
                )
            return super().generate(system=system, prompt=prompt, schema=schema)

    rn = analyze(commits, InvalidUpgradeLLM(commits))
    assert rn.upgrade_notes == ["Use the new option."]
    assert rn.issues == [
        "dropped blank upgrade note for aaaaaaaaaa",
        "dropped upgrade note for unknown or non-breaking sha bbbbbbbbbb",
        "dropped upgrade note for unknown or non-breaking sha ffffffffff",
        "dropped duplicate upgrade note for aaaaaaaaaa",
    ]


class FailingLLM:
    def generate(self, **_):
        raise LLMError("boom")


def test_falls_back_when_model_unavailable(repo: Path) -> None:
    commits = collect_commits(repo, "HEAD")
    rn = analyze(commits, FailingLLM())
    assert len(rn.notes) == 4
    assert any("model call failed" in i for i in rn.issues)


def test_strict_schema_is_self_contained() -> None:
    schema = strict_json_schema(BatchAnalysis)
    text = json.dumps(schema)
    assert "$ref" not in text and "$defs" not in text
    item = schema["properties"]["notes"]["items"]
    assert item["additionalProperties"] is False
    assert set(item["required"]) == set(CommitNote.model_fields)


class _Block:
    def __init__(self, text):
        self.type, self.text = "text", text


class _Resp:
    def __init__(self, text, stop_reason="end_turn"):
        self.content, self.stop_reason = [_Block(text)], stop_reason


class _FakeClient:
    def __init__(self, resp):
        self.resp, self.calls = resp, []
        self.beta = self
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.resp


def test_claude_backend_request_and_parse() -> None:
    from release_notes_ai.llm import ClaudeLLM

    payload = Highlights(headline="x", highlights=["a"], upgrade_notes=[]).model_dump_json()
    client = _FakeClient(_Resp(payload))
    out = ClaudeLLM(client=client).generate(system="s", prompt="p", schema=Highlights)
    assert out.highlights == ["a"]
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default"


def test_claude_backend_surfaces_refusal() -> None:
    from release_notes_ai.llm import ClaudeLLM

    client = _FakeClient(_Resp("", stop_reason="refusal"))
    with pytest.raises(LLMError):
        ClaudeLLM(client=client).generate(system="s", prompt="p", schema=Highlights)
