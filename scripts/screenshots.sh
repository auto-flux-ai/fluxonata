#!/usr/bin/env bash
# Regénère docs/img/*.png.
#   scripts/screenshots.sh          pile JETABLE : base de données et ports à elle, jeu de données fictives neuf (démonstration + vitrine) ;
#                                   les captures ne montrent jamais les restes de sessions manuelles ou de tests E2E. La pile et la base
#                                   sont supprimées à la fin. Demande PostgreSQL et Docker (scripts/dev-up.sh les a lancés).
#   scripts/screenshots.sh --dev    la pile de développement en cours (ancien comportement ; ses données telles quelles)
source "$(dirname "$0")/_common.sh"
cd "$ROOT"
if [ "${1:-}" = "--dev" ]; then
  SHOTS=1 exec "$ROOT/scripts/e2e.sh" e2e/screenshots.spec.ts e2e/shots-nouveautes.spec.ts e2e/shots-formulaires.spec.ts --workers=1
fi

load_env
DB="${ORCH_DOCS_DB:-fluxonata_docs}"
export ORCH_DB_NAME="$DB" ORCH_API_PORT="${ORCH_DOCS_API_PORT:-8110}" ORCH_WEB_PORT="${ORCH_DOCS_WEB_PORT:-5183}"
export ORCH_SECRET_KEY="${ORCH_SECRET_KEY:-docs}"
TMP="$(mktemp -d)"; PIDS=()
psql_admin() { docker exec -e PGPASSWORD="${ORCH_DB_PASSWORD:-}" "${ORCH_DB_CONTAINER:-fluxonata-db-1}" psql -U "${ORCH_DB_USER:-fluxonata}" -d postgres -qc "$1"; }
cleanup() {
  for p in "${PIDS[@]:-}"; do [ -n "$p" ] && { kill -- "-$p" 2>/dev/null || kill "$p" 2>/dev/null || true; }; done  # chaque processus est chef de son groupe (setsid)
  sleep 1; psql_admin "DROP DATABASE IF EXISTS $DB WITH (FORCE)" >/dev/null 2>&1 || true; rm -rf "$TMP"
}
trap cleanup EXIT
for port in "$ORCH_API_PORT" "$ORCH_WEB_PORT"; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then echo "Le port $port est déjà utilisé (ORCH_DOCS_API_PORT / ORCH_DOCS_WEB_PORT pour en changer)."; exit 1; fi
done

echo "→ base jetable $DB"
psql_admin "DROP DATABASE IF EXISTS $DB WITH (FORCE)"; psql_admin "CREATE DATABASE $DB"
PY="$ROOT/.venv/bin/python"
(cd backend && "$PY" manage.py migrate --noinput >/dev/null && "$PY" manage.py seed_demo >/dev/null && "$PY" manage.py seed_showcase --fake-ai >/dev/null && "$PY" manage.py seed_guided_demo >/dev/null)
echo "→ pile jetable (API $ORCH_API_PORT, interface $ORCH_WEB_PORT)"
start() { setsid nohup "$@" >"$TMP/p${#PIDS[@]}.log" 2>&1 & PIDS+=("$!"); }  # pas de sous-shell : les processus doivent rester suivis pour la fin
start bash -c "cd '$ROOT/backend' && exec '$PY' manage.py runserver 127.0.0.1:$ORCH_API_PORT --noreload"
start bash -c "cd '$ROOT/backend' && exec '$PY' manage.py run_orchestrator"
start bash -c "cd '$ROOT/backend' && exec '$PY' manage.py run_worker"
start bash -c "cd '$ROOT/frontend' && exec npm run dev -- --host 127.0.0.1"
for _ in $(seq 1 60); do curl -fs "http://127.0.0.1:$ORCH_API_PORT/api/v1/health/live/" >/dev/null 2>&1 && curl -fs "http://127.0.0.1:$ORCH_WEB_PORT/" >/dev/null 2>&1 && break; sleep 1; done
curl -fs "http://127.0.0.1:$ORCH_API_PORT/api/v1/health/live/" >/dev/null || { echo "L'API de la pile jetable ne répond pas."; tail -5 "$TMP"/*.log; exit 1; }

lib="$ROOT/.run/libs/root/usr/lib/x86_64-linux-gnu"
[ -d "$lib" ] && export LD_LIBRARY_PATH="$lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
cd "$ROOT/frontend" && npx playwright install chromium >/dev/null
SHOTS=1 npx playwright test e2e/screenshots.spec.ts e2e/shots-nouveautes.spec.ts e2e/shots-formulaires.spec.ts --workers=1
