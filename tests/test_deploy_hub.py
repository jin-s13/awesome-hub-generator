"""Tests for downstream hub deployment preparation."""

from pathlib import Path

import yaml

from scripts import deploy_hub


def write_minimal_hub(path: Path) -> None:
    path.mkdir(parents=True)
    (path / "awesome.yaml").write_text(
        yaml.safe_dump(
            {
                "project": {
                    "name": "Awesome Test Hub",
                    "description": "A test downstream hub.",
                }
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (path / "data").mkdir()
    (path / "data" / "tools.yaml").write_text("[]\n", encoding="utf-8")
    (path / "website").mkdir()
    (path / "website" / "index.html").write_text("temporary build output\n", encoding="utf-8")


def test_parse_repo_accepts_common_github_forms():
    assert deploy_hub.parse_repo("jin-s13/awesome-test-hub").full_name == "jin-s13/awesome-test-hub"
    assert deploy_hub.parse_repo("git@github.com:jin-s13/awesome-test-hub.git").full_name == "jin-s13/awesome-test-hub"
    assert deploy_hub.parse_repo("https://github.com/jin-s13/awesome-test-hub").full_name == "jin-s13/awesome-test-hub"


def test_deploy_hub_prepares_downstream_files_without_github_calls(tmp_path):
    hub = tmp_path / "awesome-test-hub"
    write_minimal_hub(hub)

    assert deploy_hub.main([str(hub), "--repo", "jin-s13/awesome-test-hub", "--no-stage"]) == 0

    config = yaml.safe_load((hub / "awesome.yaml").read_text(encoding="utf-8"))
    assert config["project"]["github_url"] == "https://github.com/jin-s13/awesome-test-hub"
    assert config["project"]["site_url"] == "https://jin-s13.github.io/awesome-test-hub"
    assert (hub / ".github/workflows/daily-update.yml").exists()
    assert (hub / "README.md").exists()
    assert (hub / "AWESOME.md").exists()
    assert (hub / "data" / "tools.yaml").exists() is False

    gitignore = (hub / ".gitignore").read_text(encoding="utf-8")
    assert ".env.secrets" in gitignore
    assert "website/" in gitignore
    assert ".local/data" not in gitignore


def test_daily_update_workflow_stages_only_public_data_files():
    workflow = (deploy_hub.ROOT / "templates" / "workflows" / "daily-update.yml").read_text(encoding="utf-8")

    assert "git add -f data/ assets/" not in workflow
    assert "git add -u assets/ data/ resource/" in workflow
    assert "git rm --cached --ignore-unmatch" in workflow
    assert "cleanup_only" in workflow
    assert "asset_prune.py --data-dir data --assets-dir assets/papers" in workflow
    assert "github.event.inputs.cleanup_only != 'true'" in workflow
    assert "data/papers.yaml" in workflow
    assert "data/github_discovery_cache.json" in workflow
    assert "data/llm_cache.db" in workflow
