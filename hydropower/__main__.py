"""Build synthetic examples or rerun a Norwegian case after restoring its inputs."""

import argparse
from pathlib import Path

from .verify import VerificationError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "study",
        nargs="?",
        choices=(
            "demo",
            "backtest",
            "holdout",
            "inflow",
            "water",
            "winter",
            "dependence",
        ),
        default="demo",
    )
    parser.add_argument("--output", type=Path, help="output directory")
    args = parser.parse_args()
    if args.study == "dependence":
        from .dependence.report import run

        output = args.output or Path("build/dependence")
    elif args.study == "winter":
        from .winter.report import run

        output = args.output or Path("build/winter")
    elif args.study == "water":
        from .water.report import run

        output = args.output or Path("build/water")
    elif args.study == "inflow":
        from .inflow_report import run_inflow as run

        output = args.output or Path("build/inflow")
    elif args.study == "holdout":
        from .holdout_report import run_holdout as run

        output = args.output or Path("build/no5-2025-04-09")
    elif args.study == "backtest":
        from .history_report import run_history as run

        output = args.output or Path("build/no5-2025-02")
    else:
        from .demo import run_demo as run

        output = args.output or Path("build/demo")
    try:
        if args.study == "winter":
            from .water.report import run as warmup

            warmup(Path("build/water"))
        report = run(output)
    except FileNotFoundError as exc:
        parser.exit(1, f"{exc}\nSee restore_prices.py --help and docs/release.md.\n")
    except VerificationError as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f"Study failed: {exc}\n")
    print(report)
    print(f"\nFiles written to {output.resolve()}")


if __name__ == "__main__":
    main()
