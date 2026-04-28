# minimax-claude-fix

Fixes the HappyCapy bug where switching from **MiniMax M2.7 → Claude** (Sonnet / Opus / Haiku)
in the same chat session crashes with:

```
API Error: 400 Invalid signature in 'thinking' block
```

---

## The Problem

MiniMax generates `thinking` blocks with short 64-char hex-hash signatures.
Claude's API requires Anthropic ECDSA signatures (~1 200 chars).

When you switch models mid-session, the server passes the old MiniMax `sdkSessionId` to
Claude, which then loads the tainted history and immediately rejects it.

Two bugs compound:

| # | Bug | Effect |
|---|-----|--------|
| 1 | MiniMax signature format ≠ Claude signature format | `400 Invalid signature` on first Claude turn |
| 2 | `clearSession()` doesn't null `sdkSessionId` in the DB | Claude inherits the wrong session ID |

---

## The Fix

`patch.py` applies **5 targeted patches** to the running HappyCapy server
(`/app/server/dist/index.js`) without rebuilding the image:

| Patch | Location | What it does |
|-------|----------|--------------|
| 1 | `Vx` constructor | Adds `sessionContextSeeds` Map for compact summaries |
| 2 | `SessionManager.clearSession()` | Also nulls `sdkSessionId` in the DB |
| 3 | `sendMessage()` | Sets session ref to null + schedules compact summary on provider switch |
| 4 | New `_scheduleCompact()` | Reads old JSONL, summarises via Haiku, stores Promise |
| 5 | `startSessionQuery()` | Awaits the summary Promise, injects it into Claude's system prompt |

After patching, the server restarts automatically via supervisord.

---

## Usage

```bash
# Apply all patches + restart server
python3 scripts/patch.py

# Install auto-reapply watcher (survives container restarts)
python3 scripts/patch.py --install-watcher

# Repair a specific stuck session by its UUID
python3 scripts/patch.py --session <SESSION_UUID>

# Dry-run: see what would be applied without touching anything
python3 scripts/patch.py --dry-run

# Check current patch + watcher status
python3 scripts/patch.py --status
```

---

## What users experience after the fix

- Switching MiniMax → Claude **no longer crashes**
- Claude receives a ~600-word compact summary of the prior MiniMax conversation
- The summary is injected into the system prompt so Claude picks up context naturally

---

## Permanent Installation (watcher)

Patches survive server restarts but are lost if the container is redeployed from source.
The watcher registers itself in `/etc/supervisord.conf` and re-applies patches within ~5 s
of any new server start-up:

```bash
python3 scripts/patch.py --install-watcher
```

Logs: `/var/log/minimax-fix-watcher.log`

---

## Files

```
scripts/
  patch.py     — main patcher + session repair + watcher installer
  watcher.py   — supervisord eventlistener that auto-reapplies patches
SKILL.md       — HappyCapy skill metadata
```
