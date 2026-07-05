"""Prune generated paper assets that are no longer referenced by public data."""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger("asset_prune")

PAPER_ASSET_RE = re.compile(r"/assets/papers/([^/\s\"')]+)(?:/|$)")


def _iter_values(value: Any):
    if isinstance(value, dict):
        for item in value.values():
            yield from _iter_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_values(item)
    else:
        yield value


def collect_referenced_paper_asset_ids(data_dir: Path) -> set[str]:
    """Collect paper asset directory ids referenced by public YAML files."""
    referenced: set[str] = set()
    for yaml_path in sorted(data_dir.glob("*.yaml")):
        try:
            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise RuntimeError(f"Failed to inspect public YAML for asset references: {yaml_path}") from exc
        for value in _iter_values(data):
            if not isinstance(value, str):
                continue
            for match in PAPER_ASSET_RE.finditer(value):
                referenced.add(match.group(1))
    return referenced


def prune_unreferenced_paper_assets(data_dir: Path, assets_dir: Path, *, dry_run: bool = False) -> list[Path]:
    """Delete paper asset directories that are not referenced by generated YAML.

    The public site only reads asset paths from YAML metadata. If a paper is filtered
    out before publication, or later removed from the display pool, its old
    ``assets/papers/<id>/`` directory should not remain in the downstream repo.
    """
    if not assets_dir.exists():
        return []
    if not assets_dir.is_dir():
        raise RuntimeError(f"Paper assets path is not a directory: {assets_dir}")

    referenced = collect_referenced_paper_asset_ids(data_dir)
    removed: list[Path] = []
    for child in sorted(assets_dir.iterdir()):
        if not child.is_dir():
            continue
        if child.name in referenced:
            continue
        removed.append(child)
        if dry_run:
            continue
        shutil.rmtree(child)

    if removed:
        logger.warning(
            "PRUNED UNREFERENCED PAPER ASSETS: removed %s stale asset directories from %s",
            len(removed),
            assets_dir,
        )
        for path in removed[:20]:
            logger.warning("  removed stale paper asset: %s", path.name)
        if len(removed) > 20:
            logger.warning("  ... and %s more stale paper asset directories", len(removed) - 20)
    return removed
