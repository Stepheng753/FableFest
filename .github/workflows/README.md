# Workflows

`deploy.yml` runs on pushes to `main` and on manual dispatch.

1. `test`: `npm ci`, `npm test`, `npm run build`, then backend `pytest`.
2. `deploy` (needs `test`): joins Tailscale, connects over SSH, pulls `main` and runs `./scripts/system.sh --start`.

Secrets: `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET`, `SERVER_IP`, `SSH_PRIVATE_KEY`.
