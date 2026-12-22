# Agent guide — SC2 Test Lab auth

Cloud agents talk to the live SC2 Test Lab with **HTTP Basic Auth only**.
Do not use Authentik's interactive web / SSO / 2FA login.

## Environment secrets

Already configured in Grok Build / Cursor Cloud Agents:

| Variable | Purpose |
|---|---|
| `SC2TESTLAB_URL` | Live Test Lab base URL (HTTPS, no trailing slash) |
| `SC2TESTLAB_USER` | Authentik service-account username for agents |
| `SC2TESTLAB_APP_PASSWORD` | Authentik **app password** (not the account login password) |

Never print, log, or commit `SC2TESTLAB_APP_PASSWORD`.

## Authentication

Always send HTTP Basic credentials:

```bash
curl -fsS -u "$SC2TESTLAB_USER:$SC2TESTLAB_APP_PASSWORD" ...
```

Or in Python (`requests` / stdlib), set `Authorization: Basic …` from
`SC2TESTLAB_USER` + `SC2TESTLAB_APP_PASSWORD`.

**Never** post those credentials to the Authentik web login form, and **never**
follow redirects to `auth.v.quailholdings.com`. That path expects browser SSO +
2FA and will fail for cloud agents.

## Allowlisted Basic Auth paths

Traefik + Authentik only accept Basic Auth on these routes (from
`urls.py` / `quickstart/urls.py`, mounted under `/test_lab/`):

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/test_lab/api/run-match-upload/` | Upload a bot zip and start a match |
| `GET` | `/test_lab/api/match/<id>/status/` | Poll match status; returns `log_url` / `replay_url` |
| `GET` | `/test_lab/log/...` | Fetch match/bot logs (use the exact `log_url` from status) |
| `GET` | `/test_lab/replay/<id>/file/` | Download the match replay file |

Other paths (`/`, `/test_lab/`, `/test_lab/match/<id>/`, `/admin/`, etc.) either
redirect to Authentik web SSO or return HTTP `418` when an `Authorization`
header is sent. Stay on the allowlist above.

## curl examples

Assume `MATCH_ID` is known (from a prior upload / status response).

Check match status:

```bash
curl -fsS -u "$SC2TESTLAB_USER:$SC2TESTLAB_APP_PASSWORD" \
  "$SC2TESTLAB_URL/test_lab/api/match/${MATCH_ID}/status/"
```

Fetch the match log (prefer the `log_url` field from the status JSON):

```bash
curl -fsS -u "$SC2TESTLAB_USER:$SC2TESTLAB_APP_PASSWORD" \
  -o "${MATCH_ID}.log" \
  "$SC2TESTLAB_URL/test_lab/log/${MATCH_ID}/"
```

Download the replay:

```bash
curl -fsS -u "$SC2TESTLAB_USER:$SC2TESTLAB_APP_PASSWORD" \
  -o "${MATCH_ID}.SC2Replay" \
  "$SC2TESTLAB_URL/test_lab/replay/${MATCH_ID}/file/"
```
