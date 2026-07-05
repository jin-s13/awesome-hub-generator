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
PAPER_ASSET_FILE_RE = re.compile(r"/assets/papers/([^/\s\"')]+)/([^/\s\"')]+)")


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


def collect_referenced_paper_asset_files(data_dir: Path) -> set[Path]:
    """Collect exact paper asset files referenced by public YAML files.

    Downstream repositories should only publish assets that the generated site
    can actually load from public metadata. PDF downloads, MinerU/PDF extraction
    figures, and other scratch artifacts must not be kept in ``main`` merely
    because they live beside a referenced teaser.
    """
    referenced: set[Path] = set()
    for yaml_path in sorted(data_dir.glob("*.yaml")):
        try:
            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise RuntimeError(f"Failed to inspect public YAML for asset references: {yaml_path}") from exc
        for value in _iter_values(data):
            if not isinstance(value, str):
                continue
            for match in PAPER_ASSET_FILE_RE.finditer(value):
                referenced.add(Path(match.group(1)) / match.group(2))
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


def prune_unpublished_paper_asset_files(data_dir: Path, assets_dir: Path, *, dry_run: bool = False) -> list[Path]:
    """Delete paper asset files that are not referenced by public YAML.

    This keeps downstream ``main`` branches small and cloneable. The public site
    should commit the exact teaser files it references, not source PDFs or
    intermediate extraction images produced while searching for those teasers.
    """
    if not assets_dir.exists():
        return []
    if not assets_dir.is_dir():
        raise RuntimeError(f"Paper assets path is not a directory: {assets_dir}")

    referenced = collect_referenced_paper_asset_files(data_dir)
    removed: list[Path] = []
    for path in sorted(assets_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            relative = path.relative_to(assets_dir)
        except ValueError as exc:
            raise RuntimeError(f"Paper asset is outside assets dir: {path}") from exc
        if relative in referenced:
            continue
        removed.append(path)
        if not dry_run:
            path.unlink()

    if not dry_run:
        for directory in sorted((path for path in assets_dir.rglob("*") if path.is_dir()), reverse=True):
            try:
                directory.rmdir()
            except OSError:
                pass

    if removed:
        logger.warning(
            "PRUNED UNPUBLISHED PAPER ASSET FILES: removed %s non-public files from %s",
            len(removed),
            assets_dir,
        )
        for path in removed[:20]:
            logger.warning("  removed unpublished paper asset: %s", path.relative_to(assets_dir))
        if len(removed) > 20:
            logger.warning("  ... and %s more unpublished paper asset files", len(removed) - 20)
    return removed


def prune_public_paper_assets(data_dir: Path, assets_dir: Path, *, dry_run: bool = False) -> list[Path]:
    """Prune stale directories and non-public files from paper assets."""
    removed = prune_unreferenced_paper_assets(data_dir, assets_dir, dry_run=dry_run)
    removed.extend(prune_unpublished_paper_asset_files(data_dir, assets_dir, dry_run=dry_run))
    return removed


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Prune downstream paper assets to the public referenced set.")
    parser.add_argument("--data-dir", default="data", help="Directory containing public YAML metadata.")
    parser.add_argument("--assets-dir", default="assets/papers", help="Directory containing paper asset subdirectories.")
    parser.add_argument("--dry-run", action="store_true", help="Report files that would be removed without deleting them.")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
    removed = prune_public_paper_assets(Path(args.data_dir), Path(args.assets_dir), dry_run=args.dry_run)
    print(f"pruned {len(removed)} paper asset paths")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
