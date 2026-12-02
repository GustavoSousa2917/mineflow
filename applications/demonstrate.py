"""Run all offline demonstrations into a new directory."""

import argparse
from pathlib import Path

from .cli import ANALYTICS, main


def run(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    args.directory.mkdir()
    outcomes = [
        main(name, ["--demo", "--output", str(args.directory / f"{name}.json")])
        for name in ANALYTICS
    ]
    outcomes.append(
        main(
            "gof_research", ["--demo", "--output", str(args.directory / "gof_research")]
        )
    )
    # The synthetic science case deliberately contains an unavailable observation.
    return int(any(outcomes[:-1]) or outcomes[-1] != 1)


if __name__ == "__main__":
    raise SystemExit(run())
