"""Build contracts/generated from models.py.

python -m contracts.export          write the files
python -m contracts.export --check  fail if they are out of date
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic.json_schema import models_json_schema

from contracts.models import WIRE_MODELS

HERE = Path(__file__).parent
OUT = HERE / "generated"


def schema_text() -> str:
    _, schema = models_json_schema([(m, "validation") for m in WIRE_MODELS], ref_template="#/$defs/{model}")
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Contracts",
        "description": "Generated from contracts/models.py. Do not edit.",
        "type": "object",
        "additionalProperties": False,
        "properties": {m.__name__: {"$ref": f"#/$defs/{m.__name__}"} for m in WIRE_MODELS},
        "$defs": schema["$defs"],
    }
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def types_text(schema: str) -> str:
    node = shutil.which("node")
    if not node or not (HERE / "node_modules").exists():
        sys.exit("Run `npm ci` in contracts/ first; Node is needed for the TypeScript types.")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "schema.json"
        src.write_text(schema, encoding="utf-8")
        run = subprocess.run([node, str(HERE / "types.mjs"), str(src)], capture_output=True, encoding="utf-8")
    if run.returncode:
        sys.exit(run.stderr)
    return run.stdout


def main() -> None:
    schema = schema_text()
    files = {"schema.json": schema, "types.ts": types_text(schema)}
    if "--check" in sys.argv[1:]:
        stale = [n for n, text in files.items()
                 if not (OUT / n).exists() or (OUT / n).read_text(encoding="utf-8") != text]
        if stale:
            sys.exit(f"Out of date: {', '.join(stale)}. Run: python -m contracts.export")
        print("generated files are up to date")
        return
    OUT.mkdir(exist_ok=True)
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
