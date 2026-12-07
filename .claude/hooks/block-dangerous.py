#!/usr/bin/env python3
"""PreToolUse hook (matcher: Bash) that blocks commands which would delete a database.

Claude Code passes the tool call as JSON on stdin. Exiting with code 2 blocks
the tool call, and whatever is written to stderr is shown to Claude as the reason.
"""

import json
import os
import re
import sys

DB_FILE = r"[\w./~-]*\.(?:db|sqlite3?|db3)\b"
# A command that actually runs SQL: the sqlite3 CLI or a Python interpreter.
SQL_RUNNER = r"\b(?:sqlite3|python[\d.]*)\b"
# cp/mv/install/ln whose last argument is a database file (the destination).
OVERWRITE_TARGET = re.compile(
    rf"\b(?:cp|mv|install|ln)\b[^|;&\n]*?\s({DB_FILE})\s*(?=$|[|;&\n])", re.IGNORECASE
)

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
    # writing over a database file with dd or tee (tee -a / --append only adds)
    (rf"\bdd\b[^|;&\n]*\bof={DB_FILE}", "overwriting a database file with dd"),
    (
        rf"\btee\b(?![^|;&\n]*\s(?:-a|--append)\b)[^|;&\n]*{DB_FILE}",
        "overwriting a database file with tee",
    ),
    # git clean -x / -X also deletes gitignored files, which includes expense_tracker.db
    (
        r"\bgit\s+clean\b[^|;&\n]*\s-[a-z]*x",
        "running git clean -x, which deletes gitignored files such as the database",
    ),
    # destructive SQL, only when the command actually runs sqlite3 or Python
    # (so `grep "DROP TABLE" tests` or a commit message mentioning it is fine)
    (
        # [\s\S]* spans lines: catches heredocs and multi-line `python3 -c`
        rf"{SQL_RUNNER}[\s\S]*\bDROP\s+(?:DATABASE|SCHEMA|TABLE)\b",
        "running DROP DATABASE/TABLE",
    ),
    (
        rf"\bDROP\s+(?:DATABASE|SCHEMA|TABLE)\b[^\n]*\|\s*\S*{SQL_RUNNER}",
        "running DROP DATABASE/TABLE",
    ),
    # DELETE FROM <table> with no WHERE clause wipes every row
    (
        rf"{SQL_RUNNER}[\s\S]*\bDELETE\s+FROM\s+[\w\"\[\]`]+\s*(?=[;\"')\n]|$)",
        "running DELETE FROM without a WHERE clause",
    ),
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
    cwd = payload.get("cwd") or os.getcwd()

    for pattern, reason in DANGEROUS_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            block(reason, command)

    # cp/mv/install/ln onto a database file that already exists replaces it
    for match in OVERWRITE_TARGET.finditer(command):
        target = os.path.join(cwd, os.path.expanduser(match.group(1)))
        if os.path.exists(target):
            block(f"overwriting the existing database file {match.group(1)}", command)

    sys.exit(0)


def block(reason: str, command: str) -> None:
    print(
        f"BLOCKED by block-dangerous.py: this command looks like it is {reason}.\n"
        f"Command: {command}\n"
        "Database deletion is not allowed. Ask the user to run it manually if it is really intended.",
        file=sys.stderr,
    )
    sys.exit(2)


if __name__ == "__main__":
    main()
