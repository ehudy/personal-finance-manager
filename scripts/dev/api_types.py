"""Writes the TypeScript types of the API, so that the interface and the server cannot disagree unnoticed.

api_types.py            write frontend/src/api/schema.d.ts
api_types.py --check    only say whether the file is up to date
"""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from tools import FRONTEND, node_env, npm, run_script

from pfm.api.app import build_api

TARGET = FRONTEND / "src" / "api" / "schema.d.ts"


def generate() -> str:
    with tempfile.TemporaryDirectory() as folder:
        description, result = Path(folder) / "api.json", Path(folder) / "schema.d.ts"
        description.write_text(json.dumps(build_api().openapi()), encoding="utf-8")
        command = npm("exec", "--no", "--", "openapi-typescript", str(description), "--output", str(result))
        subprocess.run(command, cwd=FRONTEND, env=node_env(), check=True, capture_output=True)
        return result.read_text(encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the TypeScript types of the API")
    parser.add_argument("--check", action="store_true", help="only say whether the file is up to date")
    options = parser.parse_args()
    text = generate()
    current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
    if options.check:
        print("The API types are up to date." if text == current else "The API types are old. Run api_types.py.")
        return int(text != current)
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.name}.")
    return 0


if __name__ == "__main__":
    run_script(main)
