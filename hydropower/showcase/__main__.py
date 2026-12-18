"""Build the offline review from the project root."""

import argparse
from pathlib import Path

from . import render


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("build/showcase"))
    args = parser.parse_args()
    render(Path.cwd(), args.output)
    print(args.output / "index.html")


if __name__ == "__main__":
    main()
