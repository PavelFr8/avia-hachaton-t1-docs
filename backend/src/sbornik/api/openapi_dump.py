"""Печатает OpenAPI-схему: python -m sbornik.api.openapi_dump."""

import json
import sys

from sbornik.api.main import app


def main() -> None:
    json.dump(app.openapi(), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
