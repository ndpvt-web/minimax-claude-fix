#!/usr/bin/env python3
"""
minimax-fix-watcher — supervisord eventlistener
------------------------------------------------
Watches for express_server restarts (e.g. after a container redeploy) and
automatically re-applies minimax-claude-fix patches whenever they are lost.

Runs permanently as a supervisord [eventlistener] program.
Do not run this script directly — supervisord manages it.

Logs go to stderr (captured by supervisord as stderr_logfile).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

PATCH_SCRIPT = str(Path(__file__).parent / "patch.py")
SERVER_JS = "/app/server/dist/index.js"

# Quick-check detection strings — same as patch.py PATCHES detection fields
DETECTION_STRINGS = [
    "sessionContextSeeds=new Map",
    "Failed to clear persisted sdkSessionId",
    "r=null;this._scheduleCompact",
    "Injected compact context seed for session",
    "minimax->claude switch",
]


def log(msg):
    sys.stderr.write(f"[minimax-fix-watcher] {msg}\n")
    sys.stderr.flush()


def write_stdout(s):
    sys.stdout.write(s)
    sys.stdout.flush()


def patches_applied():
    try:
        with open(SERVER_JS, "r", errors="replace") as f:
            content = f.read()
        return all(d in content for d in DETECTION_STRINGS)
    except Exception as e:
        log(f"Could not read server file: {e} — assuming patches present")
        return True


def main():
    log("Starting up — watching for express_server restarts")

    while True:
        # Signal to supervisord that we are ready for the next event
        write_stdout("READY\n")

        # Read event header line
        header_line = sys.stdin.readline()
        if not header_line:
            log("stdin closed — exiting")
            break

        # Parse key:value pairs from header
        headers = {}
        for tok in header_line.split():
            if ":" in tok:
                k, v = tok.split(":", 1)
                headers[k] = v

        event_name = headers.get("eventname", "")
        payload_len = int(headers.get("len", 0))

        # Read payload
        payload = sys.stdin.read(payload_len) if payload_len > 0 else ""

        # Only care about express_server entering RUNNING state
        if event_name == "PROCESS_STATE_RUNNING" and "processname:express_server" in payload:
            log("express_server entered RUNNING state — checking patches...")

            # Brief pause to let the server finish initializing
            time.sleep(3)

            if patches_applied():
                log("All patches already applied — nothing to do")
            else:
                log("Patches missing (likely a redeploy) — applying now...")
                result = subprocess.run(
                    ["python3", PATCH_SCRIPT],
                    capture_output=True,
                    text=True,
                )
                # Forward patch.py output to our log
                for line in (result.stdout + result.stderr).splitlines():
                    log(f"  {line}")
                if result.returncode == 0:
                    log("Patches re-applied successfully")
                else:
                    log("ERROR: patch script exited non-zero — manual check needed")

        # Acknowledge the event so supervisord sends the next one
        write_stdout("RESULT 2\nOK")


if __name__ == "__main__":
    main()
