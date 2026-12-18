"""Check archived prices offline, or restore missing files from one explicit source."""

import argparse
import json
import sys
from contextlib import closing
from datetime import date
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from time import sleep

DATA = Path(__file__).resolve().parent / "data"
HOST = "www.hvakosterstrommen.no"
WATER = ("no3-transfer/day-ahead", "no3-water")
STUDIES = {
    "dependence": ("no3-dependence/history", "no3-dependence/day-ahead"),
    "winter": (*WATER, "no3-winter/history", "no3-winter/day-ahead"),
    "water": WATER,
    "backtest": ("no5",),
    "holdout": ("no5-holdout",),
}
# Pin the archive membership and the original per-file digests together.
MANIFESTS = {
    "no3-transfer/day-ahead": "ab854c332dd5aa4f61122046b347a588ccca10f9bfb19c07993aed8213b0d7d8",
    "no3-water": "6541ee6787f8f71a977d50ea5a48b6428ee775901da652943d19513e3bf01bd5",
    "no3-winter/history": "b6c4f75eae6e55140f73f054987553bd24fb92432b4874446ec6e3df7152ecbb",
    "no3-winter/day-ahead": "1d687ca7152804fc778c1c672a0852383f51f986a32813a48eb6315495f4b2f7",
    "no3-dependence/history": "b5cd981d25ca55671e58424332ad2776ec10473cad87b0cdce4242c93aa54706",
    "no3-dependence/day-ahead": "1f616ab0c543022f919ca06577a23a463ecc400872a84b23c997cd52224fda16",
    "no5": "3fac40e02f7706938a4dfd5260f6cfa6d0dea66b3c2c98266fd9de1588f2deeb",
    "no5-holdout": "3ae8912593a62c27743fd7047353c8685d39c256102513052d2ba51c0e93441d",
}


def verify(raw, expected, path):
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {path}. The original bytes are required.")


def entries(study):
    for folder in STUDIES[study]:
        manifest = DATA / folder / "manifest.json"
        if manifest.resolve() != manifest:
            raise ValueError(f"unexpected link in {manifest}")
        raw = manifest.read_bytes()
        verify(raw, MANIFESTS[folder], manifest)
        area = folder.split("-")[0].upper()
        for key, item in json.loads(raw).items():
            day = date.fromisoformat(key)
            route = f"/api/v1/prices/{day:%Y/%m-%d}_{area}.json"
            if key != str(day) or item["url"] != f"https://{HOST}{route}":
                raise ValueError(f"unexpected source for {folder} on {day}")
            yield Path(folder) / f"{day}_{area}.json", route, item["sha256"]


def fetch(route):
    # A direct connection to the one allowed host. Never follow redirects.
    with closing(HTTPSConnection(HOST, timeout=20)) as connection:
        connection.request("GET", route)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"{route} returned HTTP {response.status}")
        return response.read(65536)


def restore(study, from_dir=None, download=False):
    missing = []
    count = 0
    for path, route, digest in entries(study):
        count += 1
        target = DATA / path
        if target.is_symlink():
            raise ValueError(f"unexpected link at {target}")
        if target.exists():
            verify(target.read_bytes(), digest, path)
        else:
            missing.append((path, route, digest))
    print(f"{study}: {count - len(missing)} verified, {len(missing)} missing.")
    if from_dir is None and not download:
        return

    for i, (path, route, digest) in enumerate(missing):
        if download:
            if i:
                sleep(1)
            raw = fetch(route)
        else:
            raw = (from_dir / path).read_bytes()
        verify(raw, digest, path)
        with (DATA / path).open("xb") as stream:
            stream.write(raw)
        if (i + 1) % 25 == 0 or i + 1 == len(missing):
            print(f"Restored {i + 1}/{len(missing)} files.", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--study", required=True, choices=STUDIES)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--from-dir", type=Path, help="copy from a local data/ archive")
    source.add_argument("--download", action="store_true", help=f"request missing days from {HOST}")
    args = parser.parse_args(argv)
    try:
        restore(args.study, args.from_dir, args.download)
    except (OSError, HTTPException, ValueError) as exc:
        sys.exit(f"Restore stopped. {exc}")


if __name__ == "__main__":
    main()
