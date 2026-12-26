#!/usr/bin/env python3
"""Download a reproducible slice of the AIOps 2026 Benchmark.

The raw benchmark data is kept outside git under data/. We do not bundle it
because the upstream repository does not currently declare a license.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import httpx

REPO = "RyanQT7/AIOps-2026-Benchmark"
BRANCH = "main"
RELEASE_TAG = "dataset"
API = "https://api.github.com"
RAW = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

REFERENCE_FILES = [
    "manifest.csv",
    "DATA_DESCRIPTION.md",
    "docs/FAULT_TAXONOMY.md",
    "docs/NETWORK_TOPOLOGY.md",
    "metadata/fault_types.csv",
    "metadata/nodes.csv",
    "metadata/interfaces.csv",
    "metadata/links.csv",
    "groundtruth/phase1/ground_truth.jsonl",
    "groundtruth/phase2/ground_truth.jsonl",
    "groundtruth/phase3/ground_truth.jsonl",
]


def log(msg: str) -> None:
    print(f"[fetch] {msg}", flush=True)


def download(client: httpx.Client, url: str, dest: Path, expected_size: int | None = None) -> None:
    if dest.exists() and (expected_size is None or dest.stat().st_size == expected_size):
        log(f"cached {dest.relative_to(ROOT)} ({dest.stat().st_size:,} bytes)")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            with client.stream("GET", url, follow_redirects=True) as resp:
                resp.raise_for_status()
                total = 0
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        fh.write(chunk)
                        total += len(chunk)
            if expected_size is not None and total != expected_size:
                raise RuntimeError(f"size mismatch for {dest.name}: got {total}, expected {expected_size}")
            tmp.replace(dest)
            log(f"downloaded {dest.relative_to(ROOT)} ({total:,} bytes)")
            return
        except Exception as exc:  # network hiccups are common on shared links
            last_error = exc
            log(f"attempt {attempt} failed for {url}: {type(exc).__name__}: {exc}")
            time.sleep(2 * attempt)
    raise RuntimeError(f"could not download {url}") from last_error


def fetch_reference(client: httpx.Client, ref_dir: Path) -> None:
    for rel in REFERENCE_FILES:
        dest = ref_dir / rel.replace("/", "__")
        if dest.exists() and dest.stat().st_size > 0:
            continue
        download(client, f"{RAW}/{rel}", dest)
    manifest = ref_dir / "manifest.csv"
    with manifest.open(newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    log(f"manifest lists {len(rows)} archives")


def archive_short_name(archive_stem: str) -> str:
    """Short, filesystem-friendly id such as p2_chengdu_20260919_20260921."""
    phase, site, start, end = archive_stem.split("_")
    return f"p{phase.removeprefix('phase')}_{site}_{start[:8]}_{end[:8]}"


def extract_safely(zip_path: Path, dest_dir: Path) -> None:
    """Extract CSV members flat by basename; short paths avoid Windows MAX_PATH issues."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            target = PurePosixPath(member.filename)
            if target.is_absolute() or ".." in target.parts:
                raise RuntimeError(f"unsafe zip member: {member.filename}")
            if member.is_dir():
                continue
            if target.name in seen:
                raise RuntimeError(f"duplicate member basename: {target.name}")
            seen.add(target.name)
            out = dest_dir / target.name
            if out.exists() and out.stat().st_size == member.file_size:
                continue
            with zf.open(member) as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
    log(f"extracted {zip_path.name} -> {dest_dir.relative_to(ROOT)}")

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--phase", type=int, default=2, choices=[1, 2, 3])
    ap.add_argument("--site", default="chengdu")
    ap.add_argument("--part", default="all", help="1-based partition index within phase+site, a comma list, or all")
    ap.add_argument("--no-extract", action="store_true")
    args = ap.parse_args()

    client = httpx.Client(timeout=httpx.Timeout(60.0, read=300.0), headers={"User-Agent": "ntad-research-agent"})
    ref_dir = DATA / "reference"
    fetch_reference(client, ref_dir)
    with (ref_dir / "manifest.csv").open(newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    candidates = [r for r in rows if r["phase"] == str(args.phase) and r["site_code"] == args.site]
    candidates.sort(key=lambda r: r["start_utc"])
    if not candidates:
        log(f"no archives for phase={args.phase} site={args.site}")
        return 2
    if args.part == "all":
        selected = candidates
    else:
        wanted = {int(p) for p in args.part.split(",") if p.strip()}
        selected = [r for i, r in enumerate(candidates, 1) if i in wanted]
        if not selected:
            log(f"invalid --part; available 1..{len(candidates)}")
            return 2

    release_url = f"{API}/repos/{REPO}/releases/tags/{RELEASE_TAG}"
    assets: dict[str, dict] = {}
    api_ok = True
    try:
        rel = client.get(release_url)
        rel.raise_for_status()
        assets = {a["name"]: a for a in rel.json()["assets"]}
    except httpx.HTTPError as exc:
        # Unauthenticated GitHub API calls are rate-limited; release assets are
        # still downloadable from their stable direct URL.
        api_ok = False
        log(f"release API unavailable ({type(exc).__name__}); using direct release asset URLs")

    summary = {"source_repo": REPO, "release": RELEASE_TAG, "fetched_at_utc": datetime.now(timezone.utc).isoformat(), "archives": []}
    for row in selected:
        name = row["archive"]
        if api_ok and name not in assets:
            log(f"asset missing from release: {name}")
            return 3
        expected = int(row["archive_bytes"])
        dest = DATA / "downloads" / name
        asset_url = assets[name]["browser_download_url"] if api_ok else f"https://github.com/{REPO}/releases/download/{RELEASE_TAG}/{name}"
        download(client, asset_url, dest, expected_size=expected)
        extract_dir = DATA / "ext" / archive_short_name(name.removesuffix(".zip"))
        if not args.no_extract:
            extract_safely(dest, extract_dir)
        summary["archives"].append({**row, "sha256": sha256(dest), "downloaded_bytes": dest.stat().st_size})
    (DATA / "fetch_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
