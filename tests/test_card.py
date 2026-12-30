"""The social card draws the live machine at publish time, never a saved picture."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
CARD = (REPO_ROOT / "scripts" / "social-card.html").read_text(encoding="utf-8")
# the page itself, without its comment (which names the PNG the workflow writes)
PAGE = re.sub(r"<!--.*?-->", "", CARD, flags=re.DOTALL)


def _draw_step() -> str:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "site.yml").read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    return next(s["run"] for s in steps if s.get("name") == "draw the social preview")


def test_the_frozen_background_picture_is_gone() -> None:
    assert not (REPO_ROOT / "assets" / "social-preview-bg.png").exists()


def test_the_card_names_no_image_file() -> None:
    assert not re.search(r"\.(png|jpe?g|webp|avif|gif)\b", PAGE, re.IGNORECASE)
    urls = re.findall(r"url\(([^)]*)\)", PAGE)
    assert urls == []
    assert "@font-face" not in PAGE


def test_the_card_frames_the_live_site_still_with_its_bar_hidden() -> None:
    assert '<iframe id="scene" src="../site/index.html?still"' in CARD
    assert ".bar{display:none}" in CARD


def test_the_draw_runs_software_webgl_and_refuses_a_card_with_no_machine() -> None:
    run = _draw_step()
    assert "--enable-unsafe-swiftshader" in run
    assert "scripts/social-card.html?n=$n" in run
    assert "grep -q 'data-scene=\"on\"'" in run
    assert "data-scene" in CARD


def test_a_refused_card_prints_what_the_frame_carried_and_gets_time_to_draw() -> None:
    run = _draw_step()
    assert "--virtual-time-budget=15000" in run
    assert "data-cls" in run
    assert "data-cls" in CARD


def test_the_draw_also_screenshots_the_readme_hero_into_the_site_folder() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "site.yml").read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    run = next(s["run"] for s in steps if s.get("name") == "draw the README picture")
    assert "--window-size=1280,800" in run
    assert "http://127.0.0.1:8123/site/index.html?still" in run
    assert "data-scene" not in run
    assert "\\bglon\\b" in run
    assert "--virtual-time-budget=15000" in run
    assert "site/hero.png" in run
    last = steps[-1]
    assert "steps.hero.outcome" in last["if"]


def test_the_draw_publishes_a_capture_record_beside_the_picture() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "site.yml").read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    run = next(s["run"] for s in steps if s.get("name") == "draw the README picture")
    assert "site/hero.capture.json" in run
    for field in ("site", "viewport", "date", "commit", "commitDate"):
        assert f'"{field}"' in run
    assert "github.sha" in run or "GITHUB_SHA" in run


def test_both_draws_refuse_reels_that_differ_from_the_footer_count() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "site.yml").read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    draws = (
        ("draw the social preview", "card.html"),
        ("draw the README picture", "hero.html"),
    )
    for name, dump in draws:
        run = next(s["run"] for s in steps if s.get("name") == name)
        assert f'node scripts/check-reels.js "$RUNNER_TEMP/{dump}"' in run


def test_the_readme_picture_is_kept_only_when_the_reels_are_at_rest() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "site.yml").read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    run = next(s["run"] for s in steps if s.get("name") == "draw the README picture")
    # the dumped page must carry the marker the scene sets once nothing moves
    assert 'data-rest="1"' in run
    assert run.index('data-rest="1"') < run.index("mv ")
    assert '"reelsAtRest": true' in run
    scene = (REPO_ROOT / "site" / "scene.js").read_text(encoding="utf-8")
    assert "data-rest" in scene


def test_the_readme_picture_opens_the_page_still_and_records_the_mode() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "site.yml").read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    run = next(s["run"] for s in steps if s.get("name") == "draw the README picture")
    assert "site/index.html?still" in run
    assert '"mode": "still"' in run


def test_a_failed_hero_draw_ships_the_last_published_picture_and_the_run_stays_red() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "site.yml").read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    names = [s.get("name") for s in steps]
    keep = steps[names.index("keep the published README picture")]
    assert keep["if"] == "steps.hero.outcome == 'failure'"
    assert "hero.png" in keep["run"]
    assert "hero.capture.json" in keep["run"]
    assert "oficiallyakshay.github.io/clonometer" in keep["run"]
    upload = next(i for i, s in enumerate(steps) if "upload-pages-artifact" in s.get("uses", ""))
    assert names.index("keep the published README picture") < upload
    assert "steps.hero.outcome == 'failure'" in steps[-1]["if"]
    assert steps[-1]["run"].rstrip().endswith("exit 1")
