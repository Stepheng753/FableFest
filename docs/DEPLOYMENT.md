# Deployment

The app runs on the home server at `/home/flash-server/Development/FableFest`, served at `fablefest.stepheng753.com` by Traefik (in the `Services` repo), which must be running with the external `proxy` network.

A push to `main` runs tests and then `./scripts/system.sh --start` on the server. Repository secrets: `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET`, `SERVER_IP`, `SSH_PRIVATE_KEY`.

## First install

```bash
git clone <repo> /home/flash-server/Development/FableFest
cd /home/flash-server/Development/FableFest
cp config/examples/access.example.json config/credentials/access.json   # create the folder first: mkdir -p config/credentials
cp config/examples/llm.example.json config/credentials/llm.json
mkdir -p backend/data/projects
./scripts/system.sh --start
```

## Upgrading a checkout from before `config/credentials/`

Do this once, **before the first deploy of the new layout**. `config/app.json` and `config/pricing.json` are now tracked, and `git pull` overwrites the server's ignored copies without warning, so back them up first. Leave the old files in place for now: the running containers still read them.

```bash
cd /home/flash-server/Development/FableFest
(umask 077; mkdir -p ~/fablefest-config-backup && cp -p config/*.json ~/fablefest-config-backup/)
mkdir -p config/credentials backend/data/projects && chmod 700 config/credentials
cp -p config/access.json config/llm.json config/credentials/
[ -f config/comfyui.json ] && cp -p config/comfyui.json config/credentials/
chmod 600 config/credentials/*.json
```

After the deploy succeeds:

```bash
rm -f config/access.json config/llm.json config/comfyui.json
diff ~/fablefest-config-backup/app.json config/app.json
diff ~/fablefest-config-backup/pricing.json config/pricing.json   # commit any server value you want to keep
```

`session.json` is created by the first `--start` from `backend/data/.auth_secret`, so signed-in browsers stay signed in. That old file can be deleted afterwards.

The API container runs as `1000:1000`. Check that `id -u` for the deploy user is 1000; otherwise make `config/credentials/*.json` readable by uid 1000.

If keys were only supplied as `COMFY_API_KEY`, `LLM_API_KEY` or `FABLEFEST_PASSWORD`, put them in the JSON files: the variables are no longer read.
