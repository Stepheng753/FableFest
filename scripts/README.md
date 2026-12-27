# Scripts

`system.sh` works from any directory.

| Flag | Does |
| :--- | :--- |
| `--start` | checks credentials and data, then `docker compose up -d --build --wait` |
| `--stop` | `docker compose down` |
| `--restart` | checks, stop, start |
| `--status` | `docker compose ps` |
| `--dev` | uvicorn with reload and Vite in the foreground; stops only those two |
| `--test` | frontend tests and build, backend pytest |
| `--help` | usage |

`--start`, `--restart` and `--dev` create `config/credentials/session.json` if missing, reusing an older `backend/data/.auth_secret` when there is one.
The key is made on the host so the containers never need write access to `config/`.
