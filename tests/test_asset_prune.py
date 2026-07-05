from __future__ import annotations

from pathlib import Path

import yaml

from scripts.asset_prune import collect_referenced_paper_asset_ids, prune_unreferenced_paper_assets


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
