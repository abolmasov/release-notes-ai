# release-notes-ai

Turns raw git history into **release notes people can read** and gives reviewers a **risk checklist**, using Claude with schema-constrained output and checks that don't depend on the model.

> Proof-of-concept. It solves a boring, real problem: someone has to read `git log` before every release and work out what changed, what breaks, and what to watch.

## What it does

```
git log v1.0.0..HEAD
      │
      ▼
┌──────────────┐   batches of 15   ┌───────────────────────┐
│ git_source   │ ────────────────▶ │ Claude (JSON schema)  │  one note per commit:
│ commits +    │                   │ classify + summarize  │  category, breaking,
│ numstat +    │                   └──────────┬────────────┘  user_facing, risk + why
│ diff excerpt │                              │
└──────────────┘                              ▼
                                  ┌───────────────────────┐
                                  │ guardrails            │  every sha exactly once,
                                  │ (deterministic)       │  unknown/duplicate dropped,
                                  └──────────┬────────────┘  gaps filled by heuristics
                                             ▼
                                  ┌───────────────────────┐
                                  │ highlights + upgrade  │  each breaking commit with no
                                  │ notes (Claude)        │  upgrade note → warning
                                  └──────────┬────────────┘
                                             ▼
                                     Markdown release notes
```

Design choices:

- **The model never writes free text that code parses.** Every call goes through `output_config.format` with a JSON schema generated from Pydantic models, and the response is validated again on our side.
- **Guardrails don't trust the model.** The model must return exactly one note per commit. Missing, duplicated, or invented shas are repaired. Upgrade notes also carry commit shas, so every missing breaking-change note is reported under *Generator warnings*, even if other upgrade notes are present. This checks coverage, not whether the prose gives correct migration steps; review notes before publishing.
- **It degrades instead of failing.** If the API is unreachable or declines, a deterministic classifier (Conventional Commits + file-path rules) fills in, and the output says so.
- **Truncation is explicit.** Diff excerpts are capped per commit, and the prompt tells the model when an excerpt is cut, so nothing is silently dropped.
- **Refusal fallback is on.** Requests use the server-side `fallbacks: "default"` option, so a safety decline is retried on a fallback model within the same call.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# No API key needed: deterministic offline mode
python examples/make_demo_repo.py /tmp/demo-repo
python -m release_notes_ai --repo /tmp/demo-repo --range v1.0.0..HEAD --version v1.1.0 --offline

# With Claude (ANTHROPIC_API_KEY, or an `ant auth login` profile)
python -m release_notes_ai --repo /path/to/your/repo --range v2.3.0..HEAD --version v2.4.0
```

Options: `--internal` includes docs, refactor, test, and build changes; `--out notes.md` writes to a file. If `--range` is omitted, the range is the last tag to `HEAD`. Set `CLAUDE_MODEL` to change the model (default `claude-opus-5-5`).

## Example output

From the demo repo in offline mode ([full file](examples/sample-output-offline.md)):

```markdown
## Upgrade notes
- Invoices now require an explicit currency

## Security
- Shorten session lifetime to 30 minutes (`92544a5`)

## Reviewer checklist
| Commit | Risk | Why |
|---|---|---|
| `a7e1886` feat!: invoices now require an explicit currency | high | breaking change |
| `92544a5` security: shorten session lifetime to 30 minutes | high | touches invoicer/auth/session.py |
```

With Claude, summaries come from reading the diff rather than the commit subject. That matters most for commits titled `wip` or `fix stuff`.

## Layout

| Path | Role |
|---|---|
| `release_notes_ai/git_source.py` | Reads commits, numstat, and capped diff excerpts using plain `git` |
| `release_notes_ai/llm.py` | `StructuredLLM` protocol, Claude backend, strict schema builder |
| `release_notes_ai/pipeline.py` | Batching, prompts, guardrails, highlights |
| `release_notes_ai/heuristics.py` | Offline classifier, also used as the fallback |
| `release_notes_ai/render.py` | Markdown output |
| `tests/` | Offline end-to-end tests, guardrail repair, mocked API contract |

## Tests

```bash
pytest -q
```

Tests build throwaway git repos and never call the network. CI also runs the tool offline against its own history.

## Next steps

- GitHub Action that comments draft notes on a release PR
- Link PR titles and issue numbers from merge commits
- Small labelled eval set (commit → expected category and breaking flag) to compare prompts and models

## License

MIT
