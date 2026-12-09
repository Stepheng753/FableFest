#!/usr/bin/env bash
# One-time server setup (run on the home server as a sudoer). Reads nothing secret.
set -euo pipefail
APP=/home/flash-server/Development/FableFest
cd "$APP"
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
sudo cp infra/server/fablefest.service /etc/systemd/system/fablefest.service
sudo cp infra/server/nginx-fablefest.conf /etc/nginx/sites-available/fablefest.stepheng753.com   # named after the domain, like the other sites
sudo ln -sf /etc/nginx/sites-available/fablefest.stepheng753.com /etc/nginx/sites-enabled/fablefest.stepheng753.com
[ -d "$HOME/Services/Nginx" ] && ln -sf /etc/nginx/sites-available/fablefest.stepheng753.com "$HOME/Services/Nginx/fablefest_nginx_conf.so"
sudo systemctl daemon-reload
sudo systemctl enable --now fablefest.service
sudo nginx -t && sudo systemctl reload nginx
echo "Done. Now place config/*.json on the server (copy from config/credential_examples/) and point DNS for fablefest.stepheng753.com at this server."
echo "The deploy user needs passwordless sudo for: systemctl restart fablefest.service, systemctl reload nginx."
