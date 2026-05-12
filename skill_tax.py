#!/usr/bin/env python3
"""
skill-tax — measure the hidden context cost of your installed Claude Code skills.

Every skill in your install loads its frontmatter (name + description) into the
system prompt of *every* session, whether you invoke it or not. That's the tax.

Usage:
    python skill_tax.py audit             # show the tax bill, sorted by cost
    python skill_tax.py audit --top 20    # top 20 most expensive skills
    python skill_tax.py audit --json      # machine-readable output
    python skill_tax.py audit --root PATH # custom Claude root (default: ~/.claude)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

try:
    import tiktoken
    _ENC = tiktoken.get_encoding("cl100k_base")
    def count_tokens(text: str) -> int:
        return len(_ENC.encode(text))
    TOKENIZER = "tiktoken/cl100k_base"
except ImportError:
    def count_tokens(text: str) -> int:
        # Rough approximation: ~4 chars per token. Install tiktoken for accuracy.
        return max(1, len(text) // 4)
    TOKENIZER = "approximate (install tiktoken for accuracy)"


@dataclass
class Skill:
    name: str
    path: str
    source: str
    frontmatter_tokens: int
    description_chars: int


def parse_frontmatter(text: str) -> tuple[str, dict]:
    """Extract YAML frontmatter block and parse a few fields without PyYAML."""
    if not text.startswith("---"):
        return "", {}
    end = text.find("\n---", 3)
    if end == -1:
        return "", {}
    block = text[3:end].strip()
    fields: dict[str, str] = {}
    current_key = None
    buf: list[str] = []
    for line in block.splitlines():
        if line and not line.startswith((" ", "\t")) and ":" in line:
            if current_key:
                fields[current_key] = "\n".join(buf).strip().strip('"').strip("'")
            current_key, _, rest = line.partition(":")
            current_key = current_key.strip()
            buf = [rest.strip()]
        else:
            buf.append(line)
    if current_key:
        fields[current_key] = "\n".join(buf).strip().strip('"').strip("'")
    return block, fields


def find_skills(claude_root: Path) -> list[Skill]:
    skills: list[Skill] = []
    for skill_md in claude_root.rglob("SKILL.md"):
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        block, fields = parse_frontmatter(text)
        if not block:
            continue
        name = fields.get("name") or skill_md.parent.name
        # The session-load cost is roughly the frontmatter block itself
        # (the harness lists name + description to the model at session start).
        load_text = f"- {name}: {fields.get('description', '')}"
        rel = skill_md.relative_to(claude_root)
        parts = rel.parts
        if parts and parts[0] == "plugins":
            source = "plugin:" + (parts[2] if len(parts) > 2 else "?")
        elif parts and parts[0] == "skills":
            source = "user"
        else:
            source = parts[0] if parts else "?"
        skills.append(Skill(
            name=name,
            path=str(skill_md),
            source=source,
            frontmatter_tokens=count_tokens(load_text),
            description_chars=len(fields.get("description", "")),
        ))
    return skills


def render_table(rows: list[tuple[str, ...]], headers: tuple[str, ...]) -> str:
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(str(cell)))
    fmt = "  ".join("{:<" + str(w) + "}" for w in widths)
    out = [fmt.format(*headers), fmt.format(*("-" * w for w in widths))]
    for r in rows:
        out.append(fmt.format(*(str(c) for c in r)))
    return "\n".join(out)


def audit(claude_root: Path, top: int | None, as_json: bool,
          by_source: bool = False) -> int:
    skills = find_skills(claude_root)
    if not skills:
        print(f"No SKILL.md files found under {claude_root}", file=sys.stderr)
        return 1
    skills.sort(key=lambda s: s.frontmatter_tokens, reverse=True)
    total_tokens = sum(s.frontmatter_tokens for s in skills)

    if as_json:
        print(json.dumps({
            "claude_root": str(claude_root),
            "tokenizer": TOKENIZER,
            "total_skills": len(skills),
            "total_session_load_tokens": total_tokens,
            "skills": [asdict(s) for s in (skills[:top] if top else skills)],
        }, indent=2))
        return 0

    by_name: dict[str, int] = {}
    for s in skills:
        by_name[s.name] = by_name.get(s.name, 0) + 1
    duplicates = {n: c for n, c in by_name.items() if c > 1}
    dup_tokens = sum(s.frontmatter_tokens for s in skills if by_name[s.name] > 1) \
                 - sum(next(x.frontmatter_tokens for x in skills if x.name == n)
                       for n in duplicates)

    print(f"Claude root: {claude_root}")
    print(f"Tokenizer:   {TOKENIZER}")
    print(f"Skills:      {len(skills)} ({len(by_name)} unique, "
          f"{len(duplicates)} duplicated)")
    print(f"Session tax: ~{total_tokens:,} tokens loaded per session")
    if duplicates:
        print(f"  of which ~{dup_tokens:,} tokens are pure duplicate listings")
    print()
    # Rough cost estimate at Sonnet input pricing ($3/MTok) and 10 sessions/day:
    monthly_sessions = 10 * 30
    monthly_tokens = total_tokens * monthly_sessions
    monthly_cost = monthly_tokens / 1_000_000 * 3.0
    print(f"At 10 sessions/day × Sonnet input price ($3/MTok):")
    print(f"  ~{monthly_tokens:,} tokens/month → ~${monthly_cost:,.2f}/month "
          f"just to *list* your skills.")
    print()
    if by_source:
        agg: dict[str, tuple[int, int]] = {}
        for s in skills:
            tok, cnt = agg.get(s.source, (0, 0))
            agg[s.source] = (tok + s.frontmatter_tokens, cnt + 1)
        rows_src = sorted(
            ((tok, cnt, src) for src, (tok, cnt) in agg.items()),
            reverse=True,
        )
        pct_rows = [
            (f"{tok:,}", f"{tok / total_tokens * 100:.1f}%", cnt, src)
            for tok, cnt, src in rows_src
        ]
        print("Cleanup leverage by source (uninstall one marketplace → big win):")
        print(render_table(pct_rows, headers=("tokens", "share", "skills", "source")))
        print()

    show = skills[:top] if top else skills
    rows = [(s.frontmatter_tokens, s.source, s.name[:60]) for s in show]
    print(render_table(rows, headers=("tokens", "source", "skill")))
    if top and len(skills) > top:
        rest = sum(s.frontmatter_tokens for s in skills[top:])
        print(f"\n... and {len(skills) - top} more skills costing {rest:,} tokens.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="skill-tax", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="Scan installed skills and report token cost")
    a.add_argument("--root", default=os.path.expanduser("~/.claude"),
                   help="Claude config root (default: ~/.claude)")
    a.add_argument("--top", type=int, default=None, help="Show only top N skills")
    a.add_argument("--json", action="store_true", help="Emit JSON")
    a.add_argument("--by-source", action="store_true",
                   help="Aggregate by source (marketplace) — shows biggest cleanup wins")
    args = parser.parse_args()
    if args.cmd == "audit":
        return audit(Path(args.root), args.top, args.json, args.by_source)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
