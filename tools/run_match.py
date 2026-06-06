#!/usr/bin/env python3
"""Run an SC2 test-lab match from a zip of bot source, then fetch the log.

Workflow:
  1. Zip the bot source directory (stdlib only, with sensible excludes).
  2. Upload it to the test-lab server and start a match.
  3. Poll the match status until it finishes (matches take up to ~15 min).
  4. Download the match log so a coding agent can grep it.

Zero third-party dependencies — only the Python standard library, so this
file can be copied into any bot repo and run with `python run_match.py`.

This tool does NOT build the zip for framework bots — packaging a sharpy /
python-sc2 ladder zip is bot-specific and already lives in each bot's repo
(e.g. Tbone's ladder_zip.py). Point the tool at a prebuilt zip (--zip) or a
build command (--build-cmd) instead.

Examples:
  # Sharpy bot: let the author's packaging build the zip, then run it:
  python run_match.py --build-cmd "python ladder_zip.py" --zip publish/bot.zip

  # Upload an already-built ladder zip vs Blizzard CheatInsane (random map):
  python run_match.py --zip publish/bot.zip

  # vs a registered custom bot (e.g. Deimos id 2) on a specific map:
  python run_match.py --zip publish/bot.zip --opponent-bot-id 2 --map "Equilibrium513AIE"

  # Trivial self-contained bot (no framework): naive directory walk:
  python run_match.py --source .

  # Just start the match and exit (don't wait/download):
  python run_match.py --zip publish/bot.zip --no-wait
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time
import uuid
import zipfile
from urllib import error, request

DEFAULT_SERVER = "http://192.168.1.15:8000"
DEFAULT_TEST_BOT_ID = 1  # TBone, as registered on the deployed instance

# Directories/files never worth shipping to the test server.
DEFAULT_EXCLUDE_DIRS = {
    ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "venv", ".venv", "env", "node_modules", "match_logs", ".idea", ".vscode",
}
DEFAULT_EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".pyd", ".log", ".SC2Replay")


def prepare_zip(args) -> bytes:
    """Produce the zip bytes to upload, using the author's packaging if given.

    Packaging a ladder/bot zip is bot-specific (sharpy, python-sc2, etc.), so
    this tool does not try to build it. Precedence:

      1. ``--build-cmd`` : run the author's build command (cwd = --source),
         then read the resulting zip from ``--zip`` (or the last stdout line
         if --zip is omitted).
      2. ``--zip``       : upload a pre-built zip as-is.
      3. neither         : fall back to a naive directory walk of --source
                           (only suitable for trivial, self-contained bots).
    """
    zip_path = args.zip
    if args.build_cmd:
        print(f"running build command: {args.build_cmd}", file=sys.stderr)
        proc = subprocess.run(
            args.build_cmd, shell=True, cwd=os.path.abspath(args.source),
            capture_output=True, text=True,
        )
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            sys.exit(f"error: build command failed (exit {proc.returncode})")
        if not zip_path:
            tail = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
            if not tail or not tail[-1].endswith(".zip"):
                sys.exit("error: --build-cmd given without --zip; the build "
                         "command must print the produced .zip path as its "
                         "last line, or pass --zip explicitly")
            zip_path = tail[-1]

    if zip_path:
        if not os.path.isabs(zip_path):
            zip_path = os.path.join(os.path.abspath(args.source), zip_path)
        if not os.path.isfile(zip_path):
            sys.exit(f"error: zip not found: {zip_path}")
        with open(zip_path, "rb") as fh:
            data = fh.read()
        print(f"uploading prebuilt zip {zip_path} ({len(data)} bytes)", file=sys.stderr)
        return data

    return walk_zip(args.source, args.exclude)


def walk_zip(source_dir: str, extra_excludes: list[str]) -> bytes:
    """Zip *source_dir* (its contents at the archive root) into memory.

    Naive fallback for self-contained bots. Framework bots (sharpy, etc.)
    should use --zip / --build-cmd instead.
    """
    source_dir = os.path.abspath(source_dir)
    if not os.path.isdir(source_dir):
        sys.exit(f"error: source dir not found: {source_dir}")

    exclude_dirs = DEFAULT_EXCLUDE_DIRS | set(extra_excludes)
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(source_dir):
            dirs[:] = [d for d in dirs if d not in exclude_dirs]
            for name in files:
                if name.endswith(DEFAULT_EXCLUDE_SUFFIXES):
                    continue
                full = os.path.join(root, name)
                if os.path.islink(full):
                    continue
                arcname = os.path.relpath(full, source_dir)
                zf.write(full, arcname)
                count += 1
    if count == 0:
        sys.exit(f"error: nothing to zip under {source_dir} (all excluded?)")
    print(f"zipped {count} file(s) from {source_dir}", file=sys.stderr)
    return buf.getvalue()


def _multipart(fields: dict[str, str], file_field: str, filename: str,
               file_bytes: bytes) -> tuple[bytes, str]:
    """Encode a multipart/form-data body. Returns (body, content_type)."""
    boundary = f"----runmatch{uuid.uuid4().hex}"
    crlf = b"\r\n"
    out = io.BytesIO()
    for key, value in fields.items():
        if value is None:
            continue
        out.write(b"--" + boundary.encode() + crlf)
        out.write(f'Content-Disposition: form-data; name="{key}"'.encode() + crlf + crlf)
        out.write(str(value).encode() + crlf)
    out.write(b"--" + boundary.encode() + crlf)
    out.write(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"'
        .encode() + crlf
    )
    out.write(b"Content-Type: application/zip" + crlf + crlf)
    out.write(file_bytes + crlf)
    out.write(b"--" + boundary.encode() + b"--" + crlf)
    return out.getvalue(), f"multipart/form-data; boundary={boundary}"


def _get_json(url: str, timeout: int = 30) -> dict:
    with request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def upload_and_start(args) -> dict:
    zip_bytes = prepare_zip(args)
    fields = {
        "test_bot_id": str(args.test_bot_id),
        "map_name": args.map or "",
        "friendly_build": args.friendly_build or "",
        "friendly_race": args.friendly_race or "",
    }
    if args.opponent_bot_id:
        fields["opponent_bot_id"] = str(args.opponent_bot_id)
    else:
        fields["difficulty"] = args.difficulty
        fields["opponent_race"] = args.opponent_race
        fields["opponent_build"] = args.opponent_build

    body, content_type = _multipart(fields, "bot_zip", "bot_source.zip", zip_bytes)
    url = f"{args.server}/test_lab/api/run-match-upload/"
    req = request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", content_type)
    try:
        with request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode())
    except error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        sys.exit(f"error: server returned HTTP {e.code}: {detail}")
    except error.URLError as e:
        sys.exit(f"error: could not reach {url}: {e.reason}")


def poll_and_download(args, match_id: int) -> int:
    status_url = f"{args.server}/test_lab/api/match/{match_id}/status/"
    deadline = time.time() + args.timeout
    last_result = None
    while time.time() < deadline:
        try:
            data = _get_json(status_url)
        except error.URLError as e:
            print(f"warn: status poll failed ({e}), retrying...", file=sys.stderr)
            time.sleep(args.poll_interval)
            continue
        result = data.get("result")
        if result != last_result:
            print(f"match {match_id}: {result}", file=sys.stderr)
            last_result = result
        if data.get("done"):
            return download_log(args, match_id, data)
        time.sleep(args.poll_interval)
    sys.exit(f"error: timed out after {args.timeout}s waiting for match {match_id}")


def download_log(args, match_id: int, status: dict) -> int:
    os.makedirs(args.log_dir, exist_ok=True)
    log_path = os.path.join(args.log_dir, f"{match_id}.log")
    log_url = f"{args.server}/test_lab/log/{match_id}/"
    try:
        with request.urlopen(log_url, timeout=60) as resp, open(log_path, "wb") as fh:
            fh.write(resp.read())
    except error.HTTPError as e:
        print(f"warn: could not download log (HTTP {e.code})", file=sys.stderr)
        log_path = None

    summary = {
        "match_id": match_id,
        "result": status.get("result"),
        "duration_in_game_time": status.get("duration_in_game_time"),
        "map_name": status.get("map_name"),
        "log_path": log_path,
        "log_url": log_url,
    }
    print(json.dumps(summary, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--server", default=os.environ.get("TEST_LAB_SERVER", DEFAULT_SERVER))
    p.add_argument("--test-bot-id", type=int,
                   default=int(os.environ.get("TEST_LAB_BOT_ID", DEFAULT_TEST_BOT_ID)))
    p.add_argument("--source", default=".",
                   help="Bot source dir; cwd for --build-cmd and base for the walk fallback")
    p.add_argument("--zip", default=None,
                   help="Upload this pre-built zip (e.g. output of your ladder_zip.py)")
    p.add_argument("--build-cmd", default=None,
                   help="Command (run in --source) that builds the zip; pair with --zip "
                        "for its output path, or have it print the .zip path last")
    p.add_argument("--exclude", action="append", default=[],
                   help="Walk-fallback only: extra directory name to exclude (repeatable)")
    # Opponent: custom bot OR Blizzard AI
    p.add_argument("--opponent-bot-id", type=int, default=None,
                   help="Registered custom-bot id to play against (else Blizzard AI)")
    p.add_argument("--difficulty", default="CheatInsane", help="Blizzard AI difficulty")
    p.add_argument("--opponent-race", default="random", help="Blizzard AI race")
    p.add_argument("--opponent-build", default="randombuild", help="Blizzard AI build")
    # Match config
    p.add_argument("--map", default=None, help="Map name (default: server picks random)")
    p.add_argument("--friendly-build", default=None, help="Build config for the test bot")
    p.add_argument("--friendly-race", default=None, help="Race override for the test bot")
    # Polling
    p.add_argument("--no-wait", action="store_true",
                   help="Start the match and print match_id without waiting")
    p.add_argument("--timeout", type=int, default=1200, help="Max seconds to wait (default 1200)")
    p.add_argument("--poll-interval", type=int, default=15, help="Seconds between status polls")
    p.add_argument("--log-dir", default="match_logs", help="Where to save the downloaded log")
    args = p.parse_args()

    started = upload_and_start(args)
    if started.get("status") != "ok":
        sys.exit(f"error: {started.get('message', started)}")
    match_id = started["match_id"]
    print(f"started match {match_id} vs {started.get('opponent')} "
          f"on {started.get('map_name')}", file=sys.stderr)

    if args.no_wait:
        print(json.dumps(started, indent=2))
        return 0
    return poll_and_download(args, match_id)


if __name__ == "__main__":
    raise SystemExit(main())
