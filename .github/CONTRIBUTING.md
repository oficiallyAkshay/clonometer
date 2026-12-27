# Contributing

clonometer stays a small, honest counter. Scope stays small on purpose.

## What we want

- **Bug fixes**, with a test that fails before the fix and passes after.
- **Consumer workflow fixes**, when the quick start no longer matches what the action needs.
- **Documentation clarifications**, when a setting or a number is unclear.

## What we decline

New subcommands, a config file format, or anything that turns this into a
dashboard. A runtime dependency, however small. Personal data in a test
fixture or an example. A feature that only one repository needs belongs in
that repository's own workflow, not in this action.

## Three hard rules

1. Standard library only at runtime, no exceptions.
2. No em dashes anywhere, code comments included.
3. One change per pull request, titled as a plain sentence stating the
   outcome: "The ledger keeps the newest partial day at its larger count".

## Run it

```bash
uv sync --all-groups
uv run pre-commit install
uv run pytest
node --test site/test/*.test.js
```

**Leanness.** Before a release, run the ponytail audit skill (a Claude Code
skill, report only, https://github.com/DietrichGebert/ponytail) in two
passes, code first and docs after the docs exist. Apply the cuts by hand.
Reject any cut that a test import or a stated spec line requires.

CodeRabbit reviews every pull request from its GitHub App, and its comments
are advisory.

Start with [AGENTS.md](../AGENTS.md) at the repo root for the layout and a
pointer back here for the rest.

## The consumer workflow

What a repository installing clonometer adds, an hourly tick pinned to a commit:

```yaml
name: clonometer
on:
  schedule: [{cron: "17 * * * *"}]
  workflow_dispatch:
permissions: {}
concurrency: {group: clonometer}
jobs:
  count:
    runs-on: ubuntu-latest
    steps:
      - uses: oficiallyAkshay/clonometer@<sha>   # pin to a commit
        with:
          token: ${{ secrets.TRAFFIC_TOKEN }}
          runs-per-day: ${{ vars.CLONOMETER_RUNS_PER_DAY }}
```

The tick runs every hour; the action counts only on its run slots and ends
any other tick in seconds, before it clones anything. Slots are spread evenly
across the UTC day from 03:00, so the default of two runs counts at 03:17 and
15:17. To change the rate, set the repository variable
`CLONOMETER_RUNS_PER_DAY` to a whole number from 1 to 24 under Settings,
Secrets and variables, Actions, Variables; the next tick uses it, with no
change to the workflow file. Unset or not a whole number means 2, and a
number outside 1 to 24 is clamped into it.

A tick also counts when the newest slot has passed with no run recorded in
the ledger since it started, so a slot GitHub delayed or skipped is caught
up on the next hourly tick. A manual run always counts. When GitHub's newest
traffic row is older than the previous UTC day, the run says so in its log
and the next slot asks again. On a private repository each tick uses at
least one Actions minute, about 720 a month out of the account's included
minutes; public repositories run free.

A repository that already runs clonometer holds its own copy of this file,
so it keeps one run a day at its old schedule until that copy gets the
hourly tick and the `runs-per-day` line.

| Action input | Default | Meaning |
| --- | --- | --- |
| `token` | required | Fine-grained token with Administration read and Contents write |
| `branch` | `badges` | Storage branch the ledger and numbers files live on |
| `metrics` | `clones` | `clones` or `clones,views` |
| `gist` | empty | Gist id to mirror the numbers files into, for a private repository |
| `gist_token` | empty | Classic token with the gist scope, required for the gist mirror; a fine-grained `token` cannot write a gist |
| `runs-per-day` | `2` | Scheduled runs that count each day, 1 to 24; pass `${{ vars.CLONOMETER_RUNS_PER_DAY }}` so the repository variable sets it. Empty or not a whole number means 2, outside 1 to 24 is clamped. A run started any other way always counts |
| `allow-restart` | `false` | For one run only: start a fresh ledger when the storage branch exists but its ledger file is missing, instead of refusing. Set it back to `false` (or remove it) right after; see the storage branch table below for why |

## The numbers file and the CLI

| Key | Type | Meaning |
| --- | --- | --- |
| `schema` | int | Always `1` |
| `repo` | string | `owner/name` the numbers belong to |
| `metric` | string | `clones` or `views` |
| `since` | date | The earliest day in the ledger, UTC |
| `updated` | date | The day this file was written, UTC |
| `window.days` | int | Always `14`, the size of GitHub's window |
| `window.count` | int | GitHub's own count for the window, as reported this run |
| `window.uniques` | int | GitHub's own uniques for the window |
| `last7`, `last7_short` | int, string | Sum of the ledger's counts over the last seven days, which falls when a busy day leaves that range, and its short form |
| `total`, `total_short` | int, string | Sum of every day's count in the ledger, and its short form: `1,234`, `12.3k`, `1.2M`, `1.2B` |
| `window_short` | string | `window.count` in the same short form |
| `badge` | string | Seven days, a bullet, all time, in short form, ready for one badge |

| File on the storage branch | Holds |
| --- | --- |
| `clones.json`, `clones-ledger.json` | The numbers file above and its ledger |
| `views.json`, `views-ledger.json` | The same for views, when views are on |

The storage branch has exactly one writer: clonometer's own publish step,
which force-pushes it fresh every run. Any other job that pushes to it with
`--force`, or that runs `git init -b badges` and pushes an orphan branch of
its own, deletes the ledger. When that happens, the next clonometer run
refuses instead of silently starting a new lifetime count from GitHub's
14-day window; `allow-restart` is the one-run recovery for it, above.

The recipe behind every badge in the README: point shields at the numbers file, on the storage branch for a public repository or the gist mirror for a private one.

```
https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/OWNER/REPO/badges/clones.json&query=$.badge&label=clones&logo=github&logoColor=white
https://img.shields.io/badge/dynamic/json?url=https://gist.githubusercontent.com/OWNER/GIST_ID/raw/clones.json&query=$.badge&label=clones&logo=github&logoColor=white
```

```json
{"schema": 1, "repo": "owner/name", "since": "2026-09-17", "last_run": "2026-09-18T03:17:42Z", "days": {"2026-09-17": {"count": 12, "uniques": 9}}}
```

`last_run` is when the run that wrote the ledger counted, in UTC; the schedule gate reads it to tell a done run slot from a due one.

Merge: each day's fields become the larger of the ledger's value and the new one, no day is ever removed. Guard: a lifetime total below the previous run's is refused and nothing is written.

```
clonometer OWNER/NAME [--write DIR] [--branch badges] [--metrics clones|clones,views] [--gist ID] [--allow-restart]
clonometer OWNER/NAME --due RUNS [--branch badges]
```

`--due` prints one line that starts with `due` or `skip` for a schedule tick at RUNS runs a day, reads only the clones ledger, writes nothing and always exits `0`.

| Variable or exit | Meaning |
| --- | --- |
| `CLONOMETER_TOKEN` | The token; `GITHUB_TOKEN` is read when it is unset and can never work |
| `CLONOMETER_API` | API root override for tests: https, or http to `localhost` or `127.0.0.1` only; default `https://api.github.com` |
| `CLONOMETER_GIST_TOKEN` | The classic token with the gist scope that `--gist` needs; a fine-grained main token cannot write a gist |
| exit `0` or `1` | Numbers printed or files written, read-only without `--write`; or one line on stderr and nothing written |
| exit `3` | Files written, but the gist refused them; one line on stderr. The action still publishes the branch, then fails the run |

Gist: with --gist, write mode PATCHes the numbers files, never the ledgers, into that gist after the files are on disk; a 401, 403 or 404 there names the gist scope of a classic token.

## What CI runs

The branch ruleset requires two checks: `ci`, the gate over `checks`, `test` and `site-tests`, and `repo-checks`. Every other row is advisory.

| Check | Runs on | Blocks merge |
| --- | --- | --- |
| pre-commit hooks (ruff, every rule set; vulture; deptry; no em dash) and pinact | `checks` | yes |
| `zizmor`, `actionlint`, `spillproof` (the one leak scan), `osv-scanner` (only a hole the pull request adds) and `lychee` (links between the repository's own files) | `repo-checks`, one step each, every pull request | yes |
| `lychee-outside` (links to other sites), `jscpd` (copies, new ones listed first in the run summary) and `agnix` (the instruction files, listed in the run summary) | `repo-checks` | no, they only warn |
| pytest with coverage | `test`, on 3.11, 3.12 and 3.14 | yes |
| site tests (`node --test site/test/*.test.js`) | `site-tests` | yes |
| coverage upload | `test`, on 3.14 only | no |
| gate | `ci` | yes |
| dependency audit | `audit`, weekly and on a pull request touching `pyproject.toml` | no |
| codeql | push, pull request and weekly | no, results in the Security tab |
| scorecard | weekly, on a branch protection rule change and by hand | no |
| readme check (`readme-check.yml`; `readmerlin` compares the README with the tree: the count badges against the commands in `readmerlin.json`; the hero is drawn by the site workflow, not saved) | `readmerlin`, on every pull request, on push to main and weekly | no |
| dependabot auto-merge | pull requests from Dependabot | no, it only arms auto-merge; the checks above still gate the merge itself |

## Test plan a change must satisfy

| Area | What a change there must prove |
| --- | --- |
| `clonometer.py` | The merge rule, the totals, the guard and both CLI modes are covered by a test that fails without the change |
| `action.yml` | The end-to-end test still runs the script step against a fake API and a throwaway bare repository, and the branch holds exactly one commit afterward |
| Docs | `lychee` in `repo-checks` resolves every relative link the README and this file name |
| `scripts/social-card.html` | The card frames the live site still, names no saved picture, and the site workflow draws it and the README hero, refusing a draw whose machine did not render (`tests/test_card.py`) |

## Git

- One branch per pull request, under `.claude/worktrees/<name>`, branch
  `claude/<name>`.
- Never commit to main.
- Never `git add -A`.
- Plain-sentence titles.
- Merges are rebases.
- Commit under a noreply address, never a personal one.

## The token

Traffic reads need a fine-grained PAT scoped to Administration
read and Contents write on that repository only, with an expiry, stored as
the secret `TRAFFIC_TOKEN`. The gist mirror needs a second, classic token with only the `gist` scope, stored as `GIST_TOKEN`; a fine-grained token cannot write a gist.
