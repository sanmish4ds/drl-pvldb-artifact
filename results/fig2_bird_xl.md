# Figure 2, BIRD-XL panels

Offline recomputation of the 951-table panels of Figure 2. No model calls. The BIRD dataset is not stored in this repository.

## Dataset

- Source: Hugging Face `HAL-9001/bird-dev`
- Revision: `837584317bf7e3d86a3f6d257bd5553b7e03e171`
- Release layout: `dev_20240627`
- License: CC BY-NC 4.0
- Files used, and their SHA256 hashes:
  - `dev.json`: `630272f2b1c44d8cef2c3b246f623355cf0bbc1e832c81061df895530dfc2f06`
  - `dev_tables.json`: `35e7f73f2bc3a3bc4def9466215f7617ff8b37e9b2837f03539a42c9e9c69d97`

The frozen bge-m3 embeddings are already in `results/dense/embeddings_bge_m3.jsonl.gz`. Spider distractor schemas are in `data/spider/tables.json`.

## Download

From the repository root, download the pinned archive and place the two metadata files where the scripts read them:

```bash
mkdir -p data/bird/dev_20240627
curl -fL -o /tmp/bird-dev.zip \
  "https://huggingface.co/datasets/HAL-9001/bird-dev/resolve/837584317bf7e3d86a3f6d257bd5553b7e03e171/dev.zip"
python3 - <<'PY'
import hashlib, zipfile
from pathlib import Path
archive = zipfile.ZipFile("/tmp/bird-dev.zip")
out = Path("data/bird/dev_20240627")
expected = {
    "dev.json": "630272f2b1c44d8cef2c3b246f623355cf0bbc1e832c81061df895530dfc2f06",
    "dev_tables.json": "35e7f73f2bc3a3bc4def9466215f7617ff8b37e9b2837f03539a42c9e9c69d97",
}
for name, digest in expected.items():
    data = archive.read(f"dev_20240627/{name}")
    got = hashlib.sha256(data).hexdigest()
    if got != digest:
        raise SystemExit(f"{name} hash mismatch: {got}")
    (out / name).write_bytes(data)
    print(name, got)
PY
```

`legacy/download_bird_dev.py` also fetches this dataset, but it writes to `data/bird_data/`. The Figure 2 script reads `data/bird/dev_20240627/`. Figure 2 needs `dev.json` and `dev_tables.json` only. The SQLite databases are not required for these panels.

## Recompute

```bash
python3 scripts/recall_fig2.py    # writes results/recall_fig2.json
```

The suite curves stay at K = 3, 5, 10, 20, 50. The BIRD-XL curves use K = 3, 5, 8, 10, 15, 20, 30, 50, the points drawn in the published figure.

A rerun on this checkout reproduced `results/recall_fig2.json`. Against the coordinates transcribed in `results/figure_comparison.json`, all 80 BIRD-XL values match, with a maximum absolute difference of 0.0040 percentage points. The DRL router reaches 67.8% all-gold coverage at K=30 and stays there at K=50. At K=50, DRL over dense, dense, and hybrid miss at least one gold table on 5.8%, 8.0%, and 9.0% of questions.

This file does not restore the other missing model-output groups or the Holm correction family.
