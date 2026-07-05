#!/usr/bin/env python3
"""Prepare and optionally publish a downstream awesome hub repository.

This script is intentionally conservative: it writes the deployable files that a
downstream hub needs, imports shared GitHub secrets when requested, and stages
only the paths that belong in the hub repository.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.repo_readme import write_repo_files
from scripts.asset_prune import prune_public_paper_assets


TRACKED_PATHS = [
    "awesome.yaml",
    "README.md",
    "README.zh-CN.md",
    "AWESOME.md",
    ".gitignore",
    ".github/workflows/daily-update.yml",
    "data",
    "assets",
    "resource",
]

TRACKED_DATA_FILES = [
    "datasets.yaml",
    "paper_taxonomy.yaml",
    "papers.yaml",
    "projects.yaml",
    "research_runs.yaml",
    "resources.yaml",
    "survey_jobs.yaml",
    "surveys.yaml",
    "taxonomy.yaml",
]

DOWNSTREAM_GITIGNORE = """# Generated website and local build output
website/
node_modules/
dist/
.astro/

# Local caches and generated probe state
*.db
*.sqlite
data/llm_cache.db
data/github_discovery_cache.json
data/github_*cache*.json
backups/

# Local secrets
.env
.env.*
!.env.example
.env.secrets

# Local/editor noise
*.log
*.pyc
__pycache__/
.DS_Store
"""


@dataclass(frozen=True)
class RepoInfo:
    owner: str
    name: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def ssh_url(self) -> str:
        return f"git@github.com:{self.full_name}.git"

    @property
    def github_url(self) -> str:
        return f"https://github.com/{self.full_name}"

    @property
    def pages_url(self) -> str:
        return f"https://{self.owner}.github.io/{self.name}"


def parse_repo(value: str) -> RepoInfo:
    raw = value.strip()
    patterns = [
        r"^git@github\.com:(?P<owner>[^/]+)/(?P<name>[^/.]+)(?:\.git)?$",
        r"^https://github\.com/(?P<owner>[^/]+)/(?P<name>[^/.]+)(?:\.git)?/?$",
        r"^(?P<owner>[^/\s]+)/(?P<name>[^/\s]+)$",
    ]
    for pattern in patterns:
        match = re.match(pattern, raw)
        if match:
            return RepoInfo(match.group("owner"), match.group("name").removesuffix(".git"))
    raise ValueError("--repo must look like owner/repo, git@github.com:owner/repo.git, or https://github.com/owner/repo")


def run_cmd(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    check: bool = True,
    capture_output: bool = False,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(args),
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=capture_output,
        check=check,
    )


def git_output(hub_dir: Path, args: Sequence[str]) -> str:
    completed = run_cmd(["git", "-C", str(hub_dir), *args], capture_output=True)
    return str(completed.stdout or "").strip()


def ensure_git_repo(hub_dir: Path) -> None:
    if not (hub_dir / ".git").exists():
        run_cmd(["git", "init"], cwd=hub_dir)
    run_cmd(["git", "-C", str(hub_dir), "branch", "-M", "main"])


def ensure_remote(hub_dir: Path, repo: RepoInfo, *, force: bool = False) -> None:
    remotes = git_output(hub_dir, ["remote"]).splitlines()
    if "origin" not in remotes:
        run_cmd(["git", "-C", str(hub_dir), "remote", "add", "origin", repo.ssh_url])
        return

    current = git_output(hub_dir, ["remote", "get-url", "origin"])
    if current == repo.ssh_url or current == repo.github_url or current == f"{repo.github_url}.git":
        return
    if not force:
        raise RuntimeError(f"origin already points to {current}; pass --force-remote to replace it")
    run_cmd(["git", "-C", str(hub_dir), "remote", "set-url", "origin", repo.ssh_url])


def create_github_repo(repo: RepoInfo, *, private: bool = False, description: str = "") -> None:
    view = run_cmd(["gh", "repo", "view", repo.full_name], check=False, capture_output=True)
    if view.returncode == 0:
        print(f"[deploy-hub] GitHub repo exists: {repo.full_name}")
        return
    visibility = "--private" if private else "--public"
    cmd = ["gh", "repo", "create", repo.full_name, visibility]
    if description:
        cmd.extend(["--description", description])
    run_cmd(cmd)


def sync_config(hub_dir: Path, repo: RepoInfo, *, site_url: str = "") -> None:
    config_path = hub_dir / "awesome.yaml"
    if not config_path.exists():
        raise FileNotFoundError(f"missing hub config: {config_path}")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    project = config.setdefault("project", {})
    project["github_url"] = repo.github_url
    project["site_url"] = (site_url or repo.pages_url).rstrip("/")
    project.setdefault("generator_repo", "jin-s13/awesome-hub-generator")
    config_path.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )


def write_standard_files(hub_dir: Path) -> None:
    workflow_src = ROOT / "templates" / "workflows" / "daily-update.yml"
    workflow_dst = hub_dir / ".github" / "workflows" / "daily-update.yml"
    workflow_dst.parent.mkdir(parents=True, exist_ok=True)
    workflow_dst.write_text(workflow_src.read_text(encoding="utf-8"), encoding="utf-8")

    (hub_dir / ".gitignore").write_text(DOWNSTREAM_GITIGNORE, encoding="utf-8")

    data_dir = hub_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    for filename in ("papers.yaml", "datasets.yaml", "projects.yaml", "resources.yaml", "research_runs.yaml"):
        path = data_dir / filename
        if not path.exists():
            path.write_text("[]\n", encoding="utf-8")
    legacy_tools = data_dir / "tools.yaml"
    if legacy_tools.exists():
        legacy_tools.unlink()

    (hub_dir / "assets" / "papers").mkdir(parents=True, exist_ok=True)
    (hub_dir / "resource").mkdir(parents=True, exist_ok=True)
    write_repo_files(hub_dir / "awesome.yaml", data_dir, hub_dir)


def configure_secrets(repo: RepoInfo, secrets_file: Path) -> None:
    if not secrets_file.exists():
        raise FileNotFoundError(f"secrets file not found: {secrets_file}")
    run_cmd(["gh", "secret", "set", "-R", repo.full_name, "-f", str(secrets_file)])


def configure_generator_variable(repo: RepoInfo, generator_repo: str) -> None:
    run_cmd(["gh", "variable", "set", "GENERATOR_REPO", "-R", repo.full_name, "--body", generator_repo])


def configure_pages(repo: RepoInfo) -> None:
    """Best-effort GitHub Pages source configuration.

    GitHub cannot enable a branch source until the branch exists in some cases,
    so this command may need to be rerun after the first workflow deploys
    gh-pages.
    """
    endpoint = f"repos/{repo.full_name}/pages"
    update = run_cmd(
        [
            "gh",
            "api",
            "-X",
            "PUT",
            endpoint,
            "-f",
            "source[branch]=gh-pages",
            "-f",
            "source[path]=/",
        ],
        check=False,
    )
    if update.returncode == 0:
        return
    run_cmd(
        [
            "gh",
            "api",
            "-X",
            "POST",
            endpoint,
            "-f",
            "source[branch]=gh-pages",
            "-f",
            "source[path]=/",
        ],
        check=False,
    )


def stage_upload_paths(hub_dir: Path) -> None:
    run_cmd(["git", "-C", str(hub_dir), "rm", "-r", "--cached", "--ignore-unmatch", "website"])
    run_cmd(["git", "-C", str(hub_dir), "rm", "--cached", "--ignore-unmatch", "data/tools.yaml"])
    run_cmd(
        [
            "git",
            "-C",
            str(hub_dir),
            "rm",
            "--cached",
            "--ignore-unmatch",
            "data/candidates.db",
            "data/llm_cache.db",
            "data/github_discovery_cache.json",
        ]
    )
    prune_public_paper_assets(hub_dir / "data", hub_dir / "assets" / "papers")
    data_files = [f"data/{filename}" for filename in TRACKED_DATA_FILES if (hub_dir / "data" / filename).exists()]
    paths = [
        "awesome.yaml",
        "README.md",
        "README.zh-CN.md",
        "AWESOME.md",
        ".gitignore",
        ".github/workflows/daily-update.yml",
        *data_files,
        "assets",
        "resource",
    ]
    run_cmd(["git", "-C", str(hub_dir), "add", "-f", *paths])


def commit_if_requested(hub_dir: Path, message: str) -> bool:
    staged = git_output(hub_dir, ["diff", "--cached", "--name-only"])
    if not staged:
        print("[deploy-hub] no staged changes to commit")
        return False
    run_cmd(["git", "-C", str(hub_dir), "commit", "-m", message])
    return True


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare and deploy a downstream awesome hub repository")
    parser.add_argument("hub_dir", help="Downstream hub directory, e.g. .local/awesome-cad-hub")
    parser.add_argument("--repo", required=True, help="GitHub repository, e.g. jin-s13/awesome-cad-hub")
    parser.add_argument("--site-url", default="", help="Override Pages URL; default is https://OWNER.github.io/REPO")
    parser.add_argument("--create-repo", action="store_true", help="Create the GitHub repository with gh if it does not exist")
    parser.add_argument("--private", action="store_true", help="Create the repository as private when --create-repo is used")
    parser.add_argument("--force-remote", action="store_true", help="Replace an existing origin remote when it differs")
    parser.add_argument("--secrets-file", default="", help="Dotenv file to import with gh secret set -f")
    parser.add_argument("--configure-pages", action="store_true", help="Best-effort configure GitHub Pages to gh-pages:/")
    parser.add_argument("--set-generator-variable", action="store_true", help="Set repository variable GENERATOR_REPO with gh")
    parser.add_argument("--generator-repo", default="jin-s13/awesome-hub-generator", help="GENERATOR_REPO variable value")
    parser.add_argument("--no-stage", action="store_true", help="Do not stage deployable paths")
    parser.add_argument("--commit", action="store_true", help="Commit staged deployment changes")
    parser.add_argument("--commit-message", default="chore: prepare hub deployment")
    parser.add_argument("--push", action="store_true", help="Push main after committing or staging")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    hub_dir = Path(args.hub_dir).resolve()
    repo = parse_repo(args.repo)
    if not hub_dir.exists():
        print(f"[deploy-hub] error: hub directory does not exist: {hub_dir}", file=sys.stderr)
        return 1

    try:
        config = yaml.safe_load((hub_dir / "awesome.yaml").read_text(encoding="utf-8")) or {}
        description = str((config.get("project") or {}).get("description") or "").strip()
        if args.create_repo:
            create_github_repo(repo, private=args.private, description=description)
        ensure_git_repo(hub_dir)
        ensure_remote(hub_dir, repo, force=args.force_remote)
        sync_config(hub_dir, repo, site_url=args.site_url)
        write_standard_files(hub_dir)
        if args.set_generator_variable:
            configure_generator_variable(repo, args.generator_repo)
        if args.secrets_file:
            configure_secrets(repo, Path(args.secrets_file).resolve())
        if args.configure_pages:
            configure_pages(repo)
        if not args.no_stage:
            stage_upload_paths(hub_dir)
        if args.commit:
            commit_if_requested(hub_dir, args.commit_message)
        if args.push:
            run_cmd(["git", "-C", str(hub_dir), "push", "-u", "origin", "main"])
    except (FileNotFoundError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"[deploy-hub] error: {exc}", file=sys.stderr)
        return 1

    print(f"[deploy-hub] ready: {repo.full_name}")
    print(f"[deploy-hub] web ui: {(args.site_url or repo.pages_url).rstrip('/')}/zh")
    print("[deploy-hub] upload paths: " + ", ".join(TRACKED_PATHS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
