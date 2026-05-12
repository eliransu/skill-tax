#!/usr/bin/env python3
"""
skill-tax — measure the hidden context cost of your Claude Code skills.

Every installed skill loads its frontmatter (name + description) into the
system prompt of *every* session, used or not. That's the tax.

Three commands, three granularities — pick what you need:

    audit   — what does each skill cost me per session? (cost only)
    usage   — what have I actually used? (mined from local transcripts)
    report  — combine both: rank cleanup candidates by (cost × never used)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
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


@dataclass
class Usage:
    name: str           # bare skill name (no plugin prefix)
    raw_names: set[str] = field(default_factory=set)  # all observed forms
    count: int = 0
    last_used: str | None = None  # ISO timestamp
    first_used: str | None = None


def _bare_name(raw: str) -> str:
    # "superpowers:brainstorming" -> "brainstorming"
    return raw.rsplit(":", 1)[-1]


def _iter_skill_invocations(claude_root: Path):
    """Yield (skill_name_raw, iso_timestamp) for every Skill tool_use in transcripts."""
    projects = claude_root / "projects"
    if not projects.is_dir():
        return
    for jsonl in projects.rglob("*.jsonl"):
        try:
            with jsonl.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"Skill"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    msg = d.get("message", {})
                    content = msg.get("content")
                    if not isinstance(content, list):
                        continue
                    ts = d.get("timestamp") or d.get("ts") or ""
                    for c in content:
                        if (isinstance(c, dict)
                                and c.get("type") == "tool_use"
                                and c.get("name") == "Skill"):
                            skill = (c.get("input") or {}).get("skill")
                            if isinstance(skill, str) and skill:
                                yield skill, ts
        except OSError:
            continue


def scan_usage(claude_root: Path) -> dict[str, Usage]:
    """Aggregate Skill tool_use invocations by bare skill name."""
    out: dict[str, Usage] = {}
    for raw, ts in _iter_skill_invocations(claude_root):
        key = _bare_name(raw)
        u = out.setdefault(key, Usage(name=key))
        u.raw_names.add(raw)
        u.count += 1
        if ts:
            if not u.first_used or ts < u.first_used:
                u.first_used = ts
            if not u.last_used or ts > u.last_used:
                u.last_used = ts
    return out


def _days_since(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        # Handle "Z" suffix
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - d).days


def usage(claude_root: Path, top: int | None, as_json: bool) -> int:
    usages = scan_usage(claude_root)
    if not usages:
        print(f"No Skill tool_use entries found under {claude_root}/projects",
              file=sys.stderr)
        return 1
    items = sorted(usages.values(), key=lambda u: u.count, reverse=True)
    if as_json:
        print(json.dumps([{
            "name": u.name,
            "raw_names": sorted(u.raw_names),
            "count": u.count,
            "first_used": u.first_used,
            "last_used": u.last_used,
        } for u in (items[:top] if top else items)], indent=2))
        return 0

    total = sum(u.count for u in items)
    print(f"Claude root: {claude_root}")
    print(f"Skills used: {len(items)} distinct (across {total:,} invocations)")
    print()
    show = items[:top] if top else items
    rows = []
    for u in show:
        ago = _days_since(u.last_used)
        ago_s = f"{ago}d ago" if ago is not None else "?"
        rows.append((u.count, ago_s, u.name[:60]))
    print(render_table(rows, headers=("uses", "last", "skill")))
    if top and len(items) > top:
        rest = sum(u.count for u in items[top:])
        print(f"\n... and {len(items) - top} more skills with {rest:,} invocations.")
    return 0


def report(claude_root: Path, top: int | None, threshold_days: int,
           as_json: bool) -> int:
    """Combined view: installed × invocations → cleanup candidates."""
    skills = find_skills(claude_root)
    usages = scan_usage(claude_root)
    if not skills:
        print(f"No SKILL.md files found under {claude_root}", file=sys.stderr)
        return 1

    # Match installed skills against usage by bare name.
    enriched = []
    for s in skills:
        u = usages.get(s.name)
        ago = _days_since(u.last_used) if u else None
        enriched.append({
            "name": s.name,
            "source": s.source,
            "tokens": s.frontmatter_tokens,
            "uses": u.count if u else 0,
            "last_used_days": ago,
        })

    # "Cleanup candidate" = installed but never used (or last used > threshold).
    candidates = [e for e in enriched
                  if e["uses"] == 0
                  or (e["last_used_days"] is not None
                      and e["last_used_days"] > threshold_days)]
    candidates.sort(key=lambda e: e["tokens"], reverse=True)
    keepers = [e for e in enriched if e not in candidates]

    total_tokens = sum(e["tokens"] for e in enriched)
    cand_tokens = sum(e["tokens"] for e in candidates)
    cand_pct = (cand_tokens / total_tokens * 100) if total_tokens else 0
    monthly_savings = cand_tokens * 10 * 30 / 1_000_000 * 3.0

    if as_json:
        print(json.dumps({
            "claude_root": str(claude_root),
            "tokenizer": TOKENIZER,
            "threshold_days": threshold_days,
            "total_skills": len(enriched),
            "total_session_tokens": total_tokens,
            "cleanup_candidates": len(candidates),
            "cleanup_tokens": cand_tokens,
            "potential_monthly_savings_usd": round(monthly_savings, 2),
            "candidates": candidates[:top] if top else candidates,
            "keepers": keepers,
        }, indent=2))
        return 0

    print(f"Claude root: {claude_root}")
    print(f"Tokenizer:   {TOKENIZER}")
    print(f"Installed:   {len(enriched)} skills, {total_tokens:,} tokens/session")
    print(f"Used:        {len(keepers)} skills invoked"
          f" (within last {threshold_days} days)")
    print(f"Candidates:  {len(candidates)} skills never used or stale"
          f" ({cand_pct:.1f}% of tax)")
    print(f"Cleanup ROI: ~{cand_tokens:,} tokens/session reclaimable"
          f" → ~${monthly_savings:,.2f}/month at 10 sessions/day")
    print()
    print("Top cleanup candidates (delete-safe candidates ranked by cost):")
    show = candidates[:top] if top else candidates
    rows = [(c["tokens"], c["source"], c["name"][:60]) for c in show]
    print(render_table(rows, headers=("tokens", "source", "skill")))
    if top and len(candidates) > top:
        rest = sum(c["tokens"] for c in candidates[top:])
        print(f"\n... and {len(candidates) - top} more candidates"
              f" costing {rest:,} tokens.")
    print()
    print("⓵ This is a recommendation, not an action — skill-tax never deletes.")
    print("  Disable via /skills, uninstall whole marketplaces via /plugin, or"
          " curate your own pruning list.")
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

    u = sub.add_parser("usage", help="What skills have you actually invoked? "
                       "(mined from ~/.claude/projects transcripts)")
    u.add_argument("--root", default=os.path.expanduser("~/.claude"))
    u.add_argument("--top", type=int, default=None)
    u.add_argument("--json", action="store_true")

    r = sub.add_parser("report", help="Combine audit + usage → ranked cleanup "
                       "candidates (does NOT delete anything)")
    r.add_argument("--root", default=os.path.expanduser("~/.claude"))
    r.add_argument("--top", type=int, default=30)
    r.add_argument("--threshold-days", type=int, default=30,
                   help="Treat skills unused for N days as candidates (default: 30)")
    r.add_argument("--json", action="store_true")

    args = parser.parse_args()
    if args.cmd == "audit":
        return audit(Path(args.root), args.top, args.json, args.by_source)
    if args.cmd == "usage":
        return usage(Path(args.root), args.top, args.json)
    if args.cmd == "report":
        return report(Path(args.root), args.top, args.threshold_days, args.json)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
