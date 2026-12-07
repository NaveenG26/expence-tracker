#!/usr/bin/env python3
"""PreToolUse hook (matcher: Bash) that blocks commands which would delete a database.

Claude Code passes the tool call as JSON on stdin. Exiting with code 2 blocks
the tool call, and whatever is written to stderr is shown to Claude as the reason.
"""

import json
import re
import sys

DB_FILE = r"[\w./~-]*\.(?:db|sqlite3?|db3)\b"

DANGEROUS_PATTERNS = [
    # rm / unlink / shred / trash on a database file (any flags)
    (
        rf"\b(?:rm|unlink|shred|trash|gio\s+trash)\b[^|;&\n]*{DB_FILE}",
        "deleting a database file",
    ),
    # find ... -delete / -exec rm on database files
    (
        rf"\bfind\b[^|;&\n]*{DB_FILE}[^|;&\n]*(?:-delete|-exec\s+rm)",
        "deleting database files with find",
    ),
    (
        rf"\bfind\b[^|;&\n]*(?:-delete|-exec\s+rm)[^|;&\n]*{DB_FILE}",
        "deleting database files with find",
    ),
    # truncating / overwriting a database file: `> app.db`, `truncate -s 0 app.db`
    (rf"(?:^|[;&|\s])>\s*{DB_FILE}", "overwriting a database file"),
    (rf"\btruncate\b[^|;&\n]*{DB_FILE}", "truncating a database file"),
    # moving a database file to /dev/null
    (rf"\bmv\b[^|;&\n]*{DB_FILE}\s+/dev/null", "moving a database file to /dev/null"),
    # destructive SQL (e.g. via sqlite3 CLI or python -c)
    (r"\bDROP\s+(?:DATABASE|SCHEMA|TABLE)\b", "running DROP DATABASE/TABLE"),
    # Python one-liners removing a database file
    (
        rf"\b(?:os\.remove|os\.unlink|Path\([^)]*\)\.unlink|shutil\.rmtree)\b[^\n]*{DB_FILE}",
        "deleting a database file from Python",
    ),
]


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(0)  # malformed input: don't block

    if payload.get("tool_name") != "Bash":
        sys.exit(0)

    command = payload.get("tool_input", {}).get("command", "")

    for pattern, reason in DANGEROUS_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            print(
                f"BLOCKED by block-dangerous.py: this command looks like it is {reason}.\n"
                f"Command: {command}\n"
                "Database deletion is not allowed. Ask the user to run it manually if it is really intended.",
                file=sys.stderr,
            )
            sys.exit(2)

    sys.exit(0)


if __name__ == "__main__":
    main()
