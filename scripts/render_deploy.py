"""
Write the deployment files for one server from deploy/deploy.env.

    python3 scripts/render_deploy.py          # writes deploy/build/

Standard library only, so it runs before anything is installed. A variable set in
the environment overrides the file.
"""

import argparse
import os
import shlex
import sys
from pathlib import Path
from string import Template

DEPLOY = Path(__file__).resolve().parent.parent / "deploy"
TEMPLATES = ("cuadra-api.service.in", "Caddyfile.in")


def read_env(path: Path) -> dict[str, str]:
    """NAME=value lines; # starts a comment."""
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        words = shlex.split(line, comments=True)
        if words:
            name, _, value = words[0].partition("=")
            values[name] = value
    return values


def render(values: dict[str, str], output: Path) -> list[Path]:
    """Fill the templates. A missing or empty value stops with its name."""
    output.mkdir(parents=True, exist_ok=True)
    written = []
    for name in TEMPLATES:
        template = Template((DEPLOY / name).read_text(encoding="utf-8"))
        needed = template.get_identifiers()
        missing = [key for key in needed if not values.get(key)]
        if missing:
            raise ValueError(f"not set: {', '.join(missing)}")
        path = output / name.removesuffix(".in")
        path.write_text(template.substitute(values), encoding="utf-8")
        written.append(path)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Render the deployment files.")
    parser.add_argument("--env", type=Path, default=DEPLOY / "deploy.env")
    parser.add_argument("--output", type=Path, default=DEPLOY / "build")
    args = parser.parse_args()
    values = read_env(args.env) if args.env.exists() else {}
    values.update({k: v for k, v in os.environ.items() if k.startswith("CUADRA_")})
    try:
        written = render(values, args.output)
    except ValueError as error:
        print(f"{error}. See deploy/deploy.env.example.", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
