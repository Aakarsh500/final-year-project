from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

DATASETS = {
    "heart-disease-uci": {
        "url": "https://archive.ics.uci.edu/static/public/45/heart%2Bdisease.zip",
        "doi": "https://doi.org/10.24432/C52P4X",
    },
    "early-diabetes-uci": {
        "url": (
            "https://archive.ics.uci.edu/static/public/529/"
            "early%2Bstage%2Bdiabetes%2Brisk%2Bprediction%2Bdataset.zip"
        ),
        "doi": "https://doi.org/10.24432/C5VG8H",
    },
    "mimic-iv-ed-demo": {
        "url": "https://www.physionet.org/content/mimic-iv-ed-demo/get-zip/2.2/",
        "doi": "https://doi.org/10.13026/jzz5-vs76",
    },
}


def download_and_extract(name: str, url: str) -> tuple[Path, str]:
    destination = RAW / name
    marker = destination / ".fetched"
    if marker.exists():
        return destination, marker.read_text(encoding="utf-8").strip()
    destination.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "DASF-Research-Prototype/0.1"})
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as handle:
        temp_path = Path(handle.name)
    try:
        with urllib.request.urlopen(request, timeout=90) as response, temp_path.open("wb") as output:
            shutil.copyfileobj(response, output)
        digest = hashlib.sha256(temp_path.read_bytes()).hexdigest()
        with zipfile.ZipFile(temp_path) as archive:
            archive.extractall(destination)
        marker.write_text(digest, encoding="utf-8")
        return destination, digest
    finally:
        temp_path.unlink(missing_ok=True)


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    failed = False
    for name, metadata in DATASETS.items():
        try:
            destination, digest = download_and_extract(name, metadata["url"])
            print(f"{name}: ready at {destination} (sha256={digest[:12]}..., {metadata['doi']})")
        except Exception as error:
            failed = True
            print(f"{name}: FAILED: {error}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
