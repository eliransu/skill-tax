# skill-tax

> **Your Claude Code skills aren't free.** Every installed skill loads into the
> system prompt of every session — used or not. `skill-tax` measures that
> hidden cost and tells you what's safe to clean up.

Three commands, three granularities — pick what you need:

| Command  | Answers                                                 |
| -------- | ------------------------------------------------------- |
| `audit`  | What does each skill **cost** me per session?           |
| `usage`  | What have I **actually used**? (mined from transcripts) |
| `report` | Combined view → **ranked cleanup candidates**           |

`skill-tax` never deletes anything. It's a recommendation, not an action.

## The number that started this

```
$ python skill_tax.py report

Installed:   2596 skills, 102,651 tokens/session
Used:        40 skills invoked (within last 30 days)
Candidates:  2556 skills never used or stale (98.6% of tax)
Cleanup ROI: ~101,198 tokens/session reclaimable → ~$91.08/month
```

2,596 installed. 40 actually used. The other 98.6% are pure tax.

## Install

```bash
git clone https://github.com/eliransu/skill-tax.git
cd skill-tax
python3 -m venv .venv && .venv/bin/pip install tiktoken   # optional, accurate
.venv/bin/python skill_tax.py report
```

Works without `tiktoken` (falls back to a chars/4 approximation).

## Commands

### `audit` — cost only

```bash
python skill_tax.py audit                # sorted bill of all skills
python skill_tax.py audit --top 20       # top 20 most expensive
python skill_tax.py audit --by-source    # group by marketplace (biggest lever)
python skill_tax.py audit --json         # machine-readable
```

### `usage` — invocations only

Scans `~/.claude/projects/*/*.jsonl` (your local transcripts) for every `Skill`
tool_use. Retroactive — no hook, no waiting.

```bash
python skill_tax.py usage                # all skills you've ever invoked
python skill_tax.py usage --top 20       # most-used
python skill_tax.py usage --json
```

### `report` — combined view + cleanup candidates

```bash
python skill_tax.py report                       # default: 30-day threshold
python skill_tax.py report --threshold-days 14   # tighter window
python skill_tax.py report --json
```

Ranks "delete candidates" by cost. A skill is a candidate if it was never
invoked OR last used > threshold days ago.

## Why this matters

The skill ecosystem has exploded. Installing a marketplace pulls every skill
in it. Each contributes a `name + description` to the skill listing the
harness sends to the model at session start.

You don't see that cost. There's no progress bar, no warning, no per-skill
billing line. But:

- It **slows every session** (more input tokens before your first message)
- It **costs money on metered plans** (input tokens × sessions × month)
- It **dilutes context** (the model picks from 2,000 skills instead of 20)
- It **happens whether the skill ever runs or not**

The most-cited workaround — disable skills via `/skills` — assumes you know
which ones you don't need. `skill-tax` gives you the data to decide.

## How cleanup actually happens

`skill-tax` is read-only. Once you have the candidate list, the cleanup
itself happens via Claude Code:

- **Uninstall a whole marketplace** via `/plugin` (biggest lever — often
  one marketplace is >90% of your tax)
- **Disable individual skills** via `/skills` (toggled-off skills stop
  loading into the session prompt)
- **Move project-only skills into the projects that use them**

Re-run `python skill_tax.py report` to confirm the drop.

## Roadmap

- [x] `audit` — installed-skill cost
- [x] `usage` — retroactive invocation history from transcripts
- [x] `report` — combined view with cleanup candidates
- [ ] `track` — PreToolUse hook for forward-looking telemetry (smoother
      than re-scanning transcripts; necessary if Anthropic changes the
      transcript format)
- [ ] Seasonal-skill detection (don't flag `pitch-deck` because you're
      not fundraising this month)
- [ ] Opt-in shareable benchmark so the community has a real distribution
- [ ] Detect duplicate `SKILL.md` files reachable via two paths
      (symlink-aware dedupe)

## Methodology notes

- "Session tax" approximates what the harness loads to make the model
  aware the skill exists. The on-the-wire format varies by Claude Code
  version, but the order of magnitude is stable: ~30–80 tokens per skill.
- Monthly cost uses Sonnet input price ($3/MTok) × 10 sessions/day.
  Adjust for your plan. Subscription users pay in latency and context
  budget instead of cash.
- `usage` matches by **bare** skill name (`superpowers:brainstorming` and
  `brainstorming` collapse to the same skill). Two installed skills with
  the same bare name share invocation credit — usually fine since they
  _are_ the same skill from different marketplaces.
- Disabled skills (toggled off in `/skills`) are not yet excluded from
  the cost side — PR welcome.

## License

MIT. See [LICENSE](LICENSE).

## Why this exists

I installed a few skill marketplaces. A month later I had 2,596 skills,
98.6% of which I'd never invoked once, costing me ~$92/month in input
tokens I never asked to spend. None of my tools told me this. So I
wrote one.

If you run this on your install, post your number. The point isn't to
shame skill ecosystems — it's to make an invisible cost visible.
