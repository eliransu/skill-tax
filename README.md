# skill-tax

> **Your Claude Code skills aren't free. Every skill you install is loaded into
> the system prompt of every session — whether you invoke it or not.**

`skill-tax` measures that hidden cost.

```
$ python skill_tax.py audit --top 5

Claude root: ~/.claude
Tokenizer:   tiktoken/cl100k_base
Skills:      2596 (1312 unique, 1266 duplicated)
Session tax: ~102,651 tokens loaded per session
  of which ~49,961 tokens are pure duplicate listings

At 10 sessions/day × Sonnet input price ($3/MTok):
  ~30,795,300 tokens/month → ~$92.39/month just to *list* your skills.
```

## Why this matters

The skill ecosystem has exploded. Marketplaces ship hundreds of skills, and
installing a marketplace pulls every skill in it — used or not. Each one
contributes a `name + description` line to the skill listing the harness sends
to the model at session start.

You don't see that cost. There's no progress bar, no warning, no per-skill
billing line. But:

- It **slows every session** (more input tokens before your first message)
- It **costs money on metered plans** (input tokens × sessions × month)
- It **dilutes context** (the model is choosing from 2,000 skills instead of 20)
- It **happens whether the skill ever runs or not**

The most-cited workaround today — disable skills via `/skills` — assumes you
know which ones you don't need. `skill-tax` gives you the data to decide.

## What it does today

- Scans every `SKILL.md` under your Claude config root (`~/.claude` by default)
- Tokenizes the listing entry each skill contributes to the session prompt
- Reports total session-load tax, monthly cost estimate, top offenders, and
  duplicate skills installed from multiple marketplaces
- No daemon, no hook required for the audit. One command.

## Install

```bash
git clone https://github.com/<you>/skill-tax.git
cd skill-tax
python3 -m venv .venv && .venv/bin/pip install tiktoken   # optional, for accuracy
.venv/bin/python skill_tax.py audit
```

Works without `tiktoken` (falls back to a chars/4 approximation).

## Usage

```bash
python skill_tax.py audit              # full sorted bill
python skill_tax.py audit --top 20     # only the top 20
python skill_tax.py audit --json       # for piping into jq / dashboards
python skill_tax.py audit --root PATH  # custom Claude root
```

## Roadmap

- [ ] `track` — PreToolUse hook that logs invocations to `~/.claude/skill-tax.jsonl`
- [ ] `report` — combine audit + tracker into a per-skill **ROI** (tokens spent
      vs. times actually used) after a 2-week observation window
- [ ] `prune` — generate a `/skills` disable list for skills with ROI below a
      threshold, with seasonal-skill detection (don't kill `pitch-deck` just
      because you're not fundraising this month)
- [ ] Shareable benchmark — opt-in submission of anonymized totals so the
      community has a real distribution to compare against

## Methodology notes

- "Session tax" approximates what the harness loads to make the model aware
  the skill exists. The actual on-the-wire format varies by Claude Code
  version, but the order of magnitude is stable: ~30–80 tokens per skill.
- The monthly cost line uses Sonnet input price ($3/MTok). Adjust for your
  plan. Subscription users pay in latency and context budget instead of cash.
- Skills loaded via plugins are counted at their installed path. Disabled
  skills (toggled off in `/skills`) are _not_ yet excluded — PR welcome.

## License

MIT. See [LICENSE](LICENSE).

## Why this exists

I installed a few skill marketplaces. A month later I had 2,596 skills, 1,266
of them duplicates, costing me ~$92/month in input tokens I never asked to
spend. None of my tools told me this. So I wrote one.

If you run this on your install, post your number. The point isn't to shame
skill ecosystems — it's to make an invisible cost visible.
