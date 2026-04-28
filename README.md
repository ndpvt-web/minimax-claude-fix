# minimax-claude-fix

Fixes the HappyCapy bug where switching from **MiniMax M2.7 to any Claude model** (Sonnet/Opus/Haiku) in the same chat session causes:

```
API Error: 400 Invalid signature in 'thinking' block
```

## The Problem

MiniMax generates `thinking` blocks with short 64-char hex-hash signatures. Claude's API requires Anthropic's ECDSA signatures (~1200 chars). When you switch models mid-session, Claude sees MiniMax's signatures in the shared session history and rejects them.

A secondary bug: the server passes the old MiniMax `sdkSessionId` to the new Claude session, causing it to load the tainted history.

## The Fix

`patch.py` applies 5 targeted patches to the HappyCapy server (`/app/server/dist/index.js`):

| # | What it does |
|---|---|
| 1 | Adds `sessionContextSeeds` Map to store compact summary Promises |
| 2 | Nulls `sdkSessionId` in the database on session clear (not just memory) |
| 3 | Detects MiniMax→Claude provider switch, clears session, schedules context summary |
| 4 | Injects the compact summary into Claude's system prompt on next query |
| 5 | Adds `_scheduleCompact()` and `_buildJSONLPath()` helper methods |

After the fix, switching from MiniMax to Claude:
- No longer crashes with the signature error
- Preserves conversation context via a ~600-word Haiku-generated summary injected into Claude's system prompt

## Usage

```bash
# Apply server patches and restart:
python3 scripts/patch.py

# Also repair a specific stuck session:
python3 scripts/patch.py --session SESSION_ID

# Check status without making changes:
python3 scripts/patch.py --status

# Dry run (preview what would be done):
python3 scripts/patch.py --dry-run

# Install auto-reapply watcher (survives server restarts):
python3 scripts/patch.py --install-watcher
```

`SESSION_ID` is the UUID in your HappyCapy URL or error message.

## Auto-Reapply Watcher

Container redeploys wipe the patches. Install the watcher once to auto-reapply them whenever the server restarts:

```bash
python3 scripts/patch.py --install-watcher
```

`watcher.py` runs as a supervisord `[eventlistener]`. When `express_server` enters `RUNNING` state, it checks whether patches are still present and re-applies them if needed. Logs: `/var/log/minimax-fix-watcher.log`.

## Files

```
scripts/
  patch.py     — main patcher: applies/checks/repairs sessions, manages watcher
  watcher.py   — supervisord eventlistener for auto-reapply on redeploy
SKILL.md       — HappyCapy skill definition (trigger conditions and docs)
```
