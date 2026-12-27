# Backend

FastAPI app (`app/`). Every route is under `/api`; docs at `/api/docs`.

| Path | Contents |
| :--- | :--- |
| `app/main.py` | routes, password gate, startup checks |
| `app/config.py` | reads `config/` and `config/credentials/` |
| `app/providers/` | Gemini, Comfy, mock |
| `workflows/` | the Wan 2.2 workflow template |
| `data/` | projects and their assets (gitignored) |
| `tests/` | pytest; temporary config and data, no network AI calls |

```bash
.venv/bin/python -m pytest -q tests   # or ../scripts/system.sh --test
```

Non-secret environment variables, for tests and local overrides: `FABLEFEST_CONFIG`, `FABLEFEST_DATA`, `FABLEFEST_STARTUP_CHECKS=off`, `FABLEFEST_AUTH=off`, `FABLEFEST_ALLOW_MOCK=1`. Do not set the last three on a server.
