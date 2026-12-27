<h1 align="center">📈 clonometer</h1>

<p align="center">
  <b>GitHub keeps your clone count for 14 days. clonometer keeps it for good.</b>
</p>

<p align="center"><a href="https://oficiallyakshay.github.io/clonometer/"><img alt="The first screen of the clonometer site: a steel counter machine shows the recent and all-time clone counts, above a bar of the same counts and a link to the source" src="https://oficiallyakshay.github.io/clonometer/hero.png" width="900"></a></p>

<p align="center">
  <a href="https://codecov.io/gh/oficiallyAkshay/clonometer"><img alt="coverage" src="https://img.shields.io/codecov/c/github/oficiallyAkshay/clonometer?logo=codecov&logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/license-MIT-2f6f4e?logo=opensourceinitiative&logoColor=white"></a>
  <a href="pyproject.toml"><img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="pyproject.toml"><img alt="zero runtime dependencies" src="https://img.shields.io/badge/dependencies-0-2f6f4e?logo=python&logoColor=white"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/oficiallyAkshay/clonometer"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/oficiallyAkshay/clonometer/badge"></a>
</p>

<p align="center">
  <a href="#badges"><img alt="clones of this repository, last seven days and all time" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/clones.json&query=$.badge&label=clones&logo=github&logoColor=white"></a>
  <a href="#badges"><img alt="views of this repository, last seven days and all time" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/views.json&query=$.badge&label=views&logo=github&logoColor=white"></a>
  <a href="https://www.bestpractices.dev/projects/14705"><img alt="OpenSSF Best Practices, passing" src="https://www.bestpractices.dev/projects/14705/badge"></a>
</p>

clonometer samples GitHub's clone count twice a day and keeps a lifetime ledger on a branch of your repository, or mirrored to a gist for a private one. It writes a numbers file that any badge can read.

Install: store a fine-grained token as `TRAFFIC_TOKEN` and add `oficiallyAkshay/clonometer` as a step in an hourly workflow, pinned to a commit.

## Features

- 🗄️ **Stored on your repo.** The ledger lives on a branch of your own repository, no other repo.
- 👀 **Views too.** One input adds page views beside clones.
- 🔒 **Private repositories work.** The gist mirror publishes a public numbers file for a badge to read.
- 🎨 **Your badge, your way.** Label, colour, style and logo are yours, clonometer ships the numbers.

## How it compares

| | [oficiallyAkshay/clonometer](https://github.com/oficiallyAkshay/clonometer) | [MShawon/github-clone-count-badge](https://github.com/MShawon/github-clone-count-badge) | [jgehrcke/github-repo-stats](https://github.com/jgehrcke/github-repo-stats) |
| --- | --- | --- | --- |
| Lifetime clone count | ✅ | ✅ | ✅ |
| Lifetime view count | ✅ | ❌ | ✅ |
| Installation | Action | Copy its workflow | Action |
| Storage | Branch or gist | Gist | Branch |
| Output | Numbers file | One badge | Reports |
| Token | Traffic read, contents write; a classic `GIST_TOKEN` with the gist scope for the gist mirror | Traffic read, gist write | Traffic read, contents write |

## Security and limits

clonometer needs one fine-grained token scoped to your repository, Administration read and Contents write. The gist mirror needs a second, classic token with only the gist scope, stored as `GIST_TOKEN`, since a fine-grained token cannot write a gist. clonometer sends each token only as a request header.

- ❌ contacts a third-party service
- ❌ sends telemetry
- ❌ touches another repository
- ❌ touches your default branch
- ❌ follows a redirect or plain http
- ❌ follows a symlink
- ❌ adds a dependency

By default, clonometer counts clones only; set `metrics` to `clones,views` to add views. The ledger's home branch is `badges` by default; set `branch` to move it. By default, no gist mirror runs; set `gist` to turn it on; a private repository's badge only works through the mirror. By default, clonometer counts twice a day; set the repository variable `CLONOMETER_RUNS_PER_DAY` to any whole number from 1 to 24 to change it, with no change to the workflow, and a slot GitHub delays or skips is caught up on the next hourly tick. Counting starts with GitHub's last 14 days at the first run, and counts include bots and CI, this action's own runs included; a scheduled workflow pauses after 60 days without a commit, and a gap past 13 days loses rows.

## Badges

Click a badge for its recipe; Both is the recommended shape.

<table width="100%">
  <tr>
    <th></th>
    <th align="center">This week</th>
    <th align="center">All time</th>
    <th align="center">Both</th>
  </tr>
  <tr>
    <th align="left">Clones</th>
    <td align="center"><a href="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/clones.json&query=$.last7_short&label=clones&suffix=%20this%20week&logo=github&logoColor=white"><img alt="Clones, this week" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/clones.json&query=$.last7_short&label=clones&suffix=%20this%20week&logo=github&logoColor=white"></a></td>
    <td align="center"><a href="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/clones.json&query=$.total_short&label=clones&suffix=%20all-time&logo=github&logoColor=white"><img alt="Clones, all time" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/clones.json&query=$.total_short&label=clones&suffix=%20all-time&logo=github&logoColor=white"></a></td>
    <td align="center"><a href="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/clones.json&query=$.badge&label=clones&logo=github&logoColor=white"><img alt="Clones, this week and all time" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/clones.json&query=$.badge&label=clones&logo=github&logoColor=white"></a></td>
  </tr>
  <tr>
    <th align="left">Views</th>
    <td align="center"><a href="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/views.json&query=$.last7_short&label=views&suffix=%20this%20week&logo=github&logoColor=white"><img alt="Views, this week" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/views.json&query=$.last7_short&label=views&suffix=%20this%20week&logo=github&logoColor=white"></a></td>
    <td align="center"><a href="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/views.json&query=$.total_short&label=views&suffix=%20all-time&logo=github&logoColor=white"><img alt="Views, all time" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/views.json&query=$.total_short&label=views&suffix=%20all-time&logo=github&logoColor=white"></a></td>
    <td align="center"><a href="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/views.json&query=$.badge&label=views&logo=github&logoColor=white"><img alt="Views, this week and all time" src="https://img.shields.io/badge/dynamic/json?url=https://raw.githubusercontent.com/oficiallyAkshay/clonometer/badges/views.json&query=$.badge&label=views&logo=github&logoColor=white"></a></td>
  </tr>
</table>
