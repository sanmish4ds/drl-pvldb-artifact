#!/usr/bin/env python3
"""Download BIRD dev split (dev.json + SQLite DBs) into data/bird_data/."""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "bird_data"


def main():
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        raise SystemExit("pip install huggingface_hub")

    OUT.mkdir(parents=True, exist_ok=True)
    print("Downloading BIRD dev.zip from HAL-9001/bird-dev …")
    zip_path = hf_hub_download(
        repo_id="HAL-9001/bird-dev",
        repo_type="dataset",
        filename="dev.zip",
        local_dir=str(OUT / "_cache"),
    )
    zip_path = Path(zip_path)
    extract_dir = OUT / "_extract"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(extract_dir)

    dev_json = None
    tables_json = None
    db_zip = None
    for p in extract_dir.rglob("dev.json"):
        dev_json = p
        break
    for p in extract_dir.rglob("dev_tables.json"):
        tables_json = p
        break
    for p in extract_dir.rglob("dev_databases.zip"):
        db_zip = p
        break

    if not dev_json or not dev_json.exists():
        raise SystemExit(f"dev.json not found under {extract_dir}")

    shutil.copy2(dev_json, OUT / "dev.json")
    if tables_json and tables_json.exists():
        shutil.copy2(tables_json, OUT / "dev_tables.json")
    if db_zip and db_zip.exists():
        dest = OUT / "dev_databases"
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        with zipfile.ZipFile(db_zip) as zf:
            zf.extractall(dest)
        nested = dest / "dev_databases"
        if nested.is_dir():
            for child in nested.iterdir():
                target = dest / child.name
                if target.exists():
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                shutil.move(str(child), str(dest))
            shutil.rmtree(nested, ignore_errors=True)
        shutil.rmtree(dest / "__MACOSX", ignore_errors=True)

    n = len(json.loads((OUT / "dev.json").read_text()))
    print(f"BIRD dev ready: {OUT} ({n} questions)")


if __name__ == "__main__":
    main()
