from __future__ import annotations

from pathlib import Path

import yaml

from scripts.asset_prune import (
    collect_referenced_paper_asset_files,
    collect_referenced_paper_asset_ids,
    prune_public_paper_assets,
    prune_unpublished_paper_asset_files,
    prune_unreferenced_paper_assets,
)


def _write_yaml(path: Path, data) -> None:
    path.write_text(yaml.dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_collect_referenced_paper_asset_ids_across_public_yaml(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _write_yaml(
        data_dir / "papers.yaml",
        [{"id": "paper-a", "preview": "/assets/papers/paper-a/teaser.png"}],
    )
    _write_yaml(
        data_dir / "datasets.yaml",
        [{"id": "dataset-a", "preview": "/assets/papers/paper-b/teaser.png"}],
    )

    assert collect_referenced_paper_asset_ids(data_dir) == {"paper-a", "paper-b"}


def test_collect_referenced_paper_asset_files_across_public_yaml(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _write_yaml(
        data_dir / "papers.yaml",
        [{"id": "paper-a", "preview": "/assets/papers/paper-a/teaser.png"}],
    )
    _write_yaml(
        data_dir / "datasets.yaml",
        [{"id": "dataset-a", "preview": "/assets/papers/paper-b/teaser.svg"}],
    )

    assert collect_referenced_paper_asset_files(data_dir) == {
        Path("paper-a/teaser.png"),
        Path("paper-b/teaser.svg"),
    }


def test_prune_unreferenced_paper_assets_removes_only_stale_dirs(tmp_path: Path):
    data_dir = tmp_path / "data"
    assets_dir = tmp_path / "assets" / "papers"
    data_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)
    _write_yaml(
        data_dir / "papers.yaml",
        [{"id": "paper-a", "preview": "/assets/papers/paper-a/teaser.png"}],
    )
    _write_yaml(
        data_dir / "datasets.yaml",
        [{"id": "dataset-a", "preview": "/assets/papers/paper-b/teaser.png"}],
    )
    for name in ("paper-a", "paper-b", "paper-stale"):
        paper_dir = assets_dir / name
        paper_dir.mkdir()
        (paper_dir / "teaser.png").write_bytes(b"png")

    removed = prune_unreferenced_paper_assets(data_dir, assets_dir)

    assert [path.name for path in removed] == ["paper-stale"]
    assert (assets_dir / "paper-a" / "teaser.png").exists()
    assert (assets_dir / "paper-b" / "teaser.png").exists()
    assert not (assets_dir / "paper-stale").exists()


def test_prune_unpublished_paper_asset_files_removes_pdf_and_intermediate_figures(tmp_path: Path):
    data_dir = tmp_path / "data"
    assets_dir = tmp_path / "assets" / "papers"
    data_dir.mkdir(parents=True)
    paper_dir = assets_dir / "paper-a"
    paper_dir.mkdir(parents=True)
    _write_yaml(
        data_dir / "papers.yaml",
        [{"id": "paper-a", "preview": "/assets/papers/paper-a/teaser.png"}],
    )
    (paper_dir / "teaser.png").write_bytes(b"png")
    (paper_dir / "paper.pdf").write_bytes(b"%PDF")
    (paper_dir / "2401.00001_fig-001.png").write_bytes(b"fig")

    removed = prune_unpublished_paper_asset_files(data_dir, assets_dir)

    assert [path.name for path in removed] == ["2401.00001_fig-001.png", "paper.pdf"]
    assert (paper_dir / "teaser.png").exists()
    assert not (paper_dir / "paper.pdf").exists()
    assert not (paper_dir / "2401.00001_fig-001.png").exists()


def test_prune_public_paper_assets_removes_stale_dirs_and_non_public_files(tmp_path: Path):
    data_dir = tmp_path / "data"
    assets_dir = tmp_path / "assets" / "papers"
    data_dir.mkdir(parents=True)
    _write_yaml(
        data_dir / "papers.yaml",
        [{"id": "paper-a", "preview": "/assets/papers/paper-a/teaser.png"}],
    )
    paper_dir = assets_dir / "paper-a"
    stale_dir = assets_dir / "paper-stale"
    paper_dir.mkdir(parents=True)
    stale_dir.mkdir(parents=True)
    (paper_dir / "teaser.png").write_bytes(b"png")
    (paper_dir / "paper.pdf").write_bytes(b"%PDF")
    (stale_dir / "teaser.png").write_bytes(b"png")

    removed = prune_public_paper_assets(data_dir, assets_dir)

    assert {path.name for path in removed} == {"paper-stale", "paper.pdf"}
    assert (paper_dir / "teaser.png").exists()
    assert not (paper_dir / "paper.pdf").exists()
    assert not stale_dir.exists()
