#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f .env.production ]] || { echo 'Crie .env.production a partir de .env.production.example'; exit 1; }
chmod 600 .env.production
compose=(docker compose --env-file .env.production)
"${compose[@]}" config --quiet
"${compose[@]}" build
"${compose[@]}" up -d --wait db redis
# Backup before migration (even on upgrades); no automatic destructive rollback.
./deploy/backup.sh
"${compose[@]}" run --rm api python manage.py check --deploy --fail-level WARNING
"${compose[@]}" run --rm api python manage.py migrate --noinput
"${compose[@]}" run --rm api python manage.py collectstatic --noinput
"${compose[@]}" up -d --wait api web billing-worker
"${compose[@]}" ps
echo 'Containers saudáveis. Valide agora HTTPS e fluxos funcionais no domínio.'
