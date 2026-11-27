# Mochi v2

The second-generation brain and desktop window for [Mochi](https://github.com/nuxdie/xpet-mochi):
one Python file (`mochi`), one brief (`MOCHI.md`), a GTK/WebKit desktop panel (`pet_panel.py`),
and a small set of sense scripts (`watch/`).

`mochi` is plumbing only: leader election between two homes, Postgres streaming replication and failover,
getting events in, running model sessions and checking how they end, semantic memory (`pgvector`),
and getting replies out. Every decision belongs to the model.

## Architecture

| Role | What runs |
|---|---|
| **Primary home** (home LAN, preferred) | `mochi-pg` (Postgres 18 + `pgvector`), `mochi-brain` (`mochi`), `mochi-link` (SSH tunnel to standby), leader services, `mochi.local` via Avahi |
| **Standby home** (cloud VPS) | `mochi-pg` (live streaming replica), `mochi-brain` (standby; promotes automatically if primary goes dark) |
| **Desktop hand** | `mochi-brain` in `hand` mode: relays the desktop pet (`xpet`), desktop window (`pet_panel.py`), and local `mochi hand desk ...` commands to whichever home leads |

## Highlights

- **Multi-model routing & quota failover:** Claude (Fable for work, Opus for independent second-pass verification and nightly review, Haiku for memory glossing), with Antigravity CLI (Gemini 4 Neon) and Codex Sol available alongside Claude and as automatic fallbacks when rate limits hit.
- **Two-home automatic failover:** Postgres streaming replication over an SSH tunnel (`units/mochi-link.service.example`) plus an out-of-band lease file (via `rclone`, `lease` in `cluster.json`) to prevent split-brain when both homes are online but blind to each other.
- **Hybrid semantic memory:** Dual multilingual local embeddings (`embedder` via `fastembed`) + LLM-generated glosses + Postgres full-text search + `pgvector` fused with reciprocal rank fusion (`mochi recall`).
- **Desktop & phone conversation window:** `pet_panel.py` (GTK3 + WebKit2GTK + libhandy) shows the conversation list (`Needs you`, `Working`, `New`, by day) and rendered Markdown threads with live light/dark theme switching, inline images, attachment uploads, wide-table breakout layout, and undoable quick-reply buttons. The mobile app uses the same `/pet-*` endpoints with a dedicated scoped phone token.
- **Self-healing code updates:** `mochi` reloads itself when its source changes and compiles cleanly; `units/prestart` rolls back automatically to the last version that ran healthy for 10 minutes if it crashes three times in three minutes.
- **Encrypted nightly backups:** `pg_dump` encrypted with OpenSSL AES-256-CBC and copied via `rclone` to configured targets in `cluster.json`.
- **Optional chat-archive sync:** `mochi archive` incrementally exports user-facing conversations to `llm-chats-archive` when `llm_archive.sync` is configured in `~/.config/mochi/sources.json`.

## Configuration

Runtime configuration and secrets live outside the repository in `~/.config/mochi2/`:

- **`node.json`** — per-machine role and identity (`{"name": "home", "role": "home", "lan": true}` or `{"name": "desk", "role": "hand"}`)
- **`cluster.json`** — shared secrets (`token`, `pg_password`, `key`, `relay`, `relay_token`, `homes`, `pigs`, `backups`, `lease`, optional `phone_token`)
- **`~/.config/mochi/`** — shared tool configs (Telegram bot, `sources.json`, OAuth tokens), synced encrypted through Postgres between homes

See `units/*.example` and `push.example` for systemd unit and deployment templates.

## Common commands

```bash
mochi status              # cluster state, leader, active runs
mochi log 50              # recent journal entries
mochi runs                # currently running sessions
mochi routine             # scheduled and conditional routines
mochi recall "query"      # semantic + full-text memory search
mochi mode dark | live    # pause/resume outgoing messages and bot polling
mochi hold "reason"       # step down cleanly for a failover drill
mochi release             # allow this home to lead again
mochi archive --dry-run   # preview conversations queued for llm-chats-archive
```

## Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```
