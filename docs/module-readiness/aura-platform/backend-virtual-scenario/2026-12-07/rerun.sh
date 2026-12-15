set -e
# SP: folder with probe.py and env.sh (DB URL, JWT secret, role env vars; env.sh is never committed)
SP=${SP:-$(cd "$(dirname "$0")" && pwd)}
cd /home/user/AURA-AI/aura_backend && . .venv/bin/activate && . $SP/env.sh
pkill -f "uvicorn aura_service" || true; sleep 2
psql -q -h 127.0.0.1 -p 55432 -U aura -d postgres -c "drop database if exists aura" -c "create database aura"
alembic upgrade head >/dev/null 2>&1
nohup uvicorn aura_service:app --port 8765 > $SP/gw.log 2>&1 &
for i in $(seq 1 60); do curl -sf localhost:8765/health/live >/dev/null && break; sleep 1; done
PYTHONPATH=. timeout 900 python $SP/probe.py $SP/results.json 2>&1 | grep -v '^{"ts"'
