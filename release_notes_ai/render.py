from __future__ import annotations

from .models import ReleaseNotes

# (section title, categories) in display order
SECTIONS = [
    ("Security", {"security"}),
    ("New features", {"feature"}),
    ("Bug fixes", {"fix"}),
    ("Performance", {"performance"}),
    ("Documentation", {"docs"}),
    ("Internal changes", {"refactor", "test", "build", "chore"}),
]


def to_markdown(rn: ReleaseNotes, include_internal: bool = False) -> str:
    out = [f"# {rn.version}", ""]
    if rn.headline:
        out += [f"**{rn.headline}**", ""]
    if rn.highlights:
        out += ["## Highlights", *[f"- {h}" for h in rn.highlights], ""]
    if rn.upgrade_notes:
        out += ["## Upgrade notes", *[f"- {u}" for u in rn.upgrade_notes], ""]

    for title, cats in SECTIONS:
        items = [n for n in rn.notes if n.category in cats and (include_internal or n.user_facing or n.breaking)]
        if not items:
            continue
        out.append(f"## {title}")
        for n in items:
            tag = " **(breaking)**" if n.breaking else ""
            out.append(f"- {n.summary}{tag} (`{n.sha[:7]}`)")
        out.append("")

    risky = [n for n in rn.notes if n.risk != "low"]
    if risky:
        out += ["## Reviewer checklist", "", "| Commit | Risk | Why |", "|---|---|---|"]
        out += [f"| `{n.sha[:7]}` {rn.commits[n.sha].subject} | {n.risk} | {n.risk_reason} |" for n in risky]
        out.append("")
    if rn.issues:
        out += ["## Generator warnings", *[f"- {i}" for i in rn.issues], ""]
    return "\n".join(out).rstrip() + "\n"
