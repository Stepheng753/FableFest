# Infra

| File | Purpose |
| :--- | :--- |
| `compose.yml` | project `fablefest`: `fablefest-api` (:8000) and `fablefest-web` (:80) behind Traefik on the external `proxy` network |
| `api.Dockerfile` | FastAPI image |
| `web.Dockerfile` | builds the frontend and serves it with nginx |
| `nginx.conf` | single-page app serving |

The build context is the repository root. Run through `scripts/system.sh`, or `docker compose -f infra/compose.yml ...`.
Both containers have health checks; the API container runs as `1000:1000`, mounts `config/` read-only and `backend/data/` read-write.
