"""Writes the API description to a file: `python -m rewindroom.openapi openapi.json`."""

import json
import sys
from pathlib import Path

from rewindroom.app import create_app
from rewindroom.config import Settings


def render() -> str:
    return json.dumps(create_app(Settings()).openapi(), indent=2) + "\n"


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(render(), encoding="utf-8")
