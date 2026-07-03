#!/usr/bin/env python3
"""Download arXiv PDFs into the hub resource directory."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Dict, List, Optional

import yaml

ROOT = Path(__file__).resolve().parents[1]
RESOURCE_DIR = ROOT / "resource"

try:
    from scripts.research_runtime import AnalysisAgent
except ImportError as e:
    print(f"[download] 警告: 无法加载本地分析模块 ({e})，使用 requests 下载")
    AnalysisAgent = None  # type: ignore


def _get_downloader():
    """获取 PDF 下载器实例"""
    if AnalysisAgent is not None:
        try:
            return AnalysisAgent()
        except Exception as e:
            print(f"[download] 本地 AnalysisAgent 初始化失败 ({e})，使用 requests 下载")
            return None
    return None


_DOWNLOADER = _get_downloader()


def load_papers() -> List[Dict]:
    """从 papers.yaml 加载论文列表"""
    data_dir = Path(os.environ.get("HUB_DATA_DIR", str(ROOT / ".local/data")))
    papers_path = data_dir / "papers.yaml"
    if not papers_path.exists():
        print(f"[download] 未找到 {papers_path}")
        return []
    with open(papers_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data if isinstance(data, list) else []


def extract_arxiv_id(paper_url: str) -> Optional[str]:
    """从 arXiv URL 中提取 ID"""
    if not paper_url:
        return None
    import re
    m = re.search(r'arxiv\.org/(?:abs|pdf)/(\d+\.\d+)', paper_url)
    return m.group(1) if m else None


def download_pdf(arxiv_id: str, target_path: Path) -> bool:
    """下载 PDF — 优先使用本地 AnalysisAgent，失败后用 requests"""
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

    if _DOWNLOADER is not None:
        try:
            pdf_bytes = _DOWNLOADER._download_pdf_bytes(pdf_url)
            if pdf_bytes and len(pdf_bytes) > 10000:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(pdf_bytes)
                print(f"[download] 已下载 (local): {arxiv_id} ({len(pdf_bytes)} bytes)")
                return True
        except Exception as e:
            print(f"[download] 本地下载器失败 {arxiv_id}: {e}，使用 requests 下载")

    # 内置下载（fallback）
    import requests
    try:
        resp = requests.get(pdf_url, timeout=60, headers={
            "User-Agent": "awesome-hub-generator/1.0",
        })
        if resp.status_code == 200 and len(resp.content) > 10000:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(resp.content)
            print(f"[download] 已下载 (内置): {arxiv_id} ({len(resp.content)} bytes)")
            return True
        else:
            print(f"[download] 下载失败 {arxiv_id}: HTTP {resp.status_code}")
            return False
    except Exception as e:
        print(f"[download] 下载异常 {arxiv_id}: {e}")
        return False


def download_all_papers(papers: Optional[List[Dict]] = None, force: bool = False) -> int:
    """下载所有论文的 PDF 到 resource/ 目录"""
    if papers is None:
        papers = load_papers()

    if not papers:
        print("[download] 没有论文需要下载")
        return 0

    downloaded = 0
    skipped = 0
    for paper in papers:
        paper_id = paper.get("id", "")
        if not paper_id:
            continue

        links = paper.get("links", {})
        paper_url = links.get("paper", "")
        arxiv_id = extract_arxiv_id(paper_url)
        if not arxiv_id:
            print(f"[download] 跳过 {paper_id}: 无法提取 arXiv ID")
            continue

        target_path = RESOURCE_DIR / paper_id / "paper.pdf"
        if target_path.exists() and not force:
            skipped += 1
            continue

        if download_pdf(arxiv_id, target_path):
            downloaded += 1
        time.sleep(1)  # Be polite to arXiv

    print(f"[download] 完成: 下载 {downloaded}, 跳过 {skipped}")
    return downloaded


def main():
    import argparse
    parser = argparse.ArgumentParser(description="下载论文 PDF 到 resource/ 目录")
    parser.add_argument("--force", action="store_true", help="强制重新下载")
    args = parser.parse_args()

    download_all_papers(force=args.force)


if __name__ == "__main__":
    main()
