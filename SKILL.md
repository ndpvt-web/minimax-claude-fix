---
name: minimax-claude-fix
description: >
  Fixes the HappyCapy bug where switching from MiniMax M2.7 to any Claude model (Sonnet/Opus/Haiku)
  in the same chat session causes "API Error: 400 Invalid signature in 'thinking' block".
  Also adds compact-on-switch context preservation so Claude gets a summary of the prior
  MiniMax conversation instead of starting blind.

  Use this skill whenever you see ANY of these:
  - "Invalid signature in 'thinking' block" error after switching models
  - User says switching from MiniMax to Claude breaks their chat
  - A specific session ID is provided that got stuck after a model switch
  - User wants to permanently fix the MiniMax→Claude model switching bug in this sandbox

  The skill is safe to run multiple times — it detects already-applied patches and skips them.
  It can also repair a specific broken session by providing its session ID.
---

# MiniMax → Claude Fix

## What This Fixes

**Root cause:** MiniMax generates `thinking` blocks with short hex-hash signatures (64 chars).
Claude's API requires Anthropic's ECDSA signatures (~1200 chars). When Claude sees MiniMax's
signatures in session history, it rejects them: `"Invalid signature in 'thinking' block"`.

A secondary bug: even when the server detects the model provider change, it still passes the
old MiniMax `sdkSessionId` to the new Claude session, causing it to load the tainted history.

## Usage

```bash
# Fix the server (applies all patches + restarts):
python3 ~/.claude/skills/minimax-claude-fix/scripts/patch.py

# Also repair a specific stuck session:
python3 ~/.claude/skills/minimax-claude-fix/scripts/patch.py --session SESSION_ID

# Check what would be applied without changing anything:
python3 ~/.claude/skills/minimax-claude-fix/scripts/patch.py --dry-run

# Repair only a session (skip server patches):
python3 ~/.claude/skills/minimax-claude-fix/scripts/patch.py --session SESSION_ID --session-only
```

`SESSION_ID` is the UUID shown in the HappyCapy URL or error message, e.g.
`983d37aa-f6f8-47a7-8e13-9e812c1e606a`.

## What the Script Does

### Server Patches (applied to `/app/server/dist/index.js`)

| # | Where | What |
|---|---|---|
| 1 | `Vx` constructor | Adds `sessionContextSeeds` Map to store compact summary Promises |
| 2 | `SessionManager.clearSession()` | Also nulls `sdkSessionId` in the database (not just memory) |
| 3 | `sendMessage()` | Sets `r=null` + schedules compact summary when MiniMax→Claude switch detected |
| 4 | New `_scheduleCompact()` method | Reads old JSONL, extracts text messages, calls Haiku to summarize, stores Promise |
| 5 | New `_buildJSONLPath()` method | Converts workspace path to Claude SDK JSONL file path |
| 6 | `startSessionQuery()` | Awaits compact Promise, injects summary into `systemPrompt.append` |

After patching, the server is restarted via supervisord.

### Session Repair (when `--session` is given)

Scans the session's JSONL history files and removes any `thinking` blocks whose `signature`
field is shorter than 200 characters (MiniMax's hex-hash format vs Anthropic's ~1200-char
ECDSA format). Backs up the original file first.

## What Users Experience After the Fix

- Switching from MiniMax to Claude **no longer crashes** with the signature error
- Claude receives a compact summary of the prior MiniMax conversation (~600 words)
- The summary is prepended to Claude's system prompt so it picks up context naturally

## Auto-Reapply on Redeploy (Watcher)

The patches survive server restarts but are lost if the container is redeployed from source
(HappyCapy pushes a new image). To make the fix truly permanent, install the supervisord
eventlistener watcher:

```bash
# Install once — survives supervisord restarts and reboots:
python3 ~/.claude/skills/minimax-claude-fix/scripts/patch.py --install-watcher

# Check status (shows watcher + patch status together):
python3 ~/.claude/skills/minimax-claude-fix/scripts/patch.py --status

# Remove the watcher if you no longer need it:
python3 ~/.claude/skills/minimax-claude-fix/scripts/patch.py --uninstall-watcher
```

The watcher (`scripts/watcher.py`) runs as a `[eventlistener]` in supervisord. Every time
`express_server` enters RUNNING state, it checks whether all 5 patches are still present.
If a redeploy wiped them, it re-applies the patches and restarts the server automatically —
within about 5 seconds of the new server starting up. Logs go to
`/var/log/minimax-fix-watcher.log`.

**The watcher itself survives container restarts** because it is registered in
`/etc/supervisord.conf` with `autostart=true`. It is only lost if the container is
redeployed from source — in which case you would re-run `patch.py --install-watcher` once.
