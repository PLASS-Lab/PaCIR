"""Run the four revision checks using the repository's pinned environment."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("structural", "exact_search", "irc", "input_errors")


def main():
    inventory = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["files"]
    paths = [name for name in inventory if name.startswith("revision/")]
    if "revision/verify.py" not in paths:
        raise ValueError("Install the complete revision bundle, including manifest.json")
    for name in paths:
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT / "revision") or not path.is_file():
            raise ValueError(f"Invalid or missing revision file: {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != inventory[name]:
            raise ValueError(f"SHA-256 mismatch: {name}")
    for module in MODULES:
        print(f"\nChecking {module}", flush=True)
        subprocess.run([sys.executable, "-B", str(ROOT / "revision" / module / "verify.py")],
                       cwd=ROOT, check=True)
    print(f"PASS: {len(MODULES)} revision checks; {len(paths)} revision file hashes")


if __name__ == "__main__":
    main()
