"""Load the InfraWatch API fixtures into the local Compose PostgreSQL service."""

import argparse
from pathlib import Path
import subprocess
import sys


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    sql = Path(__file__).resolve().with_name("seed-docker.sql")
    command = [
        "docker", "compose", "exec", "-T", "postgres",
        "psql", "-X", "-w", "-v", "ON_ERROR_STOP=1",
        "-U", "infrawatch", "-d", "infrawatch",
    ]
    try:
        with sql.open("rb") as source:
            return subprocess.run(command, cwd=sql.parent.parent, stdin=source).returncode
    except OSError as exc:
        print(f"Cannot run seed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
