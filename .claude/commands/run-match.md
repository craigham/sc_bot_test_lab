---
description: Run an SC2 test-lab match from the current bot source and fetch the log
argument-hint: "[--zip PATH] [--build-cmd CMD] [--opponent-bot-id N] [--map NAME]"
allowed-tools: Bash(python:*), Bash(python3:*)
---

Run a StarCraft II test match for the bot you are working on. This uploads a
zip of the current bot to the test-lab server, runs a match, waits for it to
finish (matches take up to ~15 minutes), and downloads the log.

Run it **in the background** so you are notified when the ~15-minute match
finishes instead of blocking.

This tool does NOT package the bot itself — building a sharpy / python-sc2
ladder zip is bot-specific. Provide the zip via one of:
- `--build-cmd "python ladder_zip.py" --zip publish/bot.zip` — build then upload
  (one-shot per iteration; this is the recommended loop for Tbone).
- `--zip publish/bot.zip` — upload an already-built ladder zip.
- `--source <dir>` — naive directory walk (only for trivial self-contained bots).

```
python3 tools/run_match.py $ARGUMENTS
```

Notes:
- Defaults: test bot = TBone (id 1), opponent = Blizzard AI `CheatInsane`,
  random map, server `http://192.168.1.15:8000`.
- `--opponent-bot-id N` plays a registered custom bot (e.g. `2` = Deimos).
- Each upload is extracted into its own isolated directory on the server and
  used for that match only, so multiple agents can run matches concurrently
  without clobbering each other or the registered bot.
- The command prints a JSON summary including `log_path`. After it completes,
  `grep` that log to evaluate the run.

When invoked, launch the CLI as a background Bash process, report the
`match_id` once the match has started, and read `log_path` from the JSON output
when the background process completes.
