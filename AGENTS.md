# AGENTS.md

clonometer is a GitHub composite Action: one Python script, standard
library only, no runtime dependencies.

| Path | What it holds |
| --- | --- |
| `clonometer.py` | The whole runtime: fetch, ledger merge, the numbers file, the CLI |
| `action.yml` | The composite action: four bash steps, gate, fetch, count and publish |
| `tests/` | pytest, fake HTTP, fake ledger, fake git |
| `scripts/` | The social card page the site workflow draws |
| `.github/workflows/site.yml` | Also draws the README hero (`site/hero.png`) and its record (`site/hero.capture.json`) at each deploy; no site picture is saved in the tree |
| `site/` | The project site and its tests, run with `node --test site/test/*.test.js` |
| `.github/workflows/` | CI gates and the dogfood workflow |

Reference: [CONTRIBUTING](.github/CONTRIBUTING.md). Read its "Three hard
rules", "What CI runs", "Test plan a change must satisfy" and "Git"
sections; read the consumer workflow and numbers file sections only when
the change touches them. The two required checks are `ci` and `repo-checks`.

Three hard rules: standard library only at runtime, no em dashes
anywhere including code comments, one change per pull request.

Facts that are easy to get wrong:

- GitHub's traffic API shows the previous UTC day as its newest row, so every count lags about one day, and a repository's first run can write zeros.
- A runner downloads a `uses:` action as a tarball, which traffic never counts as a clone. The first step of `action.yml` is the gate; the second, which runs only when the gate says due, fetches this repository with git so each counted run is a clone; keep that step.
- Short forms are exact below 10,000 (`1,000`), then one decimal with `k`, `M` or `B`, and a trailing `.0` is dropped (10000 renders `10k`). `short()` in `clonometer.py` is the one place that decides it.
- A token needs the `workflow` scope to push a change under `.github/workflows`; `gh repo create --push` fails on workflow files, so push those with git.
