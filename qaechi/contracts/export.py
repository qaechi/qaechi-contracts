"""Write the JSON Schemas from the models: python -m qaechi.contracts.export [--check]

CI runs it with --check so the committed schemas never drift from the models.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .models import MESSAGES, SPEC_VERSION

OUT = Path(__file__).parent / "schemas" / f"v{SPEC_VERSION}"
BASE_URL = "https://qaechi.github.io/schemas"


def render(name: str) -> str:
    schema = MESSAGES[name].model_json_schema(by_alias=True, mode="serialization")
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema",
              "$id": f"{BASE_URL}/v{SPEC_VERSION}/{name}.schema.json", **schema}
    return json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    check = "--check" in (argv if argv is not None else sys.argv[1:])
    OUT.mkdir(parents=True, exist_ok=True)
    stale = []
    for name in MESSAGES:
        path = OUT / f"{name}.schema.json"
        text = render(name)
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != text:
            stale.append(path.name)
            if not check:
                path.write_text(text, encoding="utf-8", newline="\n")
    if check and stale:
        print("schemas out of date, run: python -m qaechi.contracts.export", *stale, sep="\n  ")
        return 1
    print("schemas up to date" if check else f"wrote {len(MESSAGES)} schemas to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
