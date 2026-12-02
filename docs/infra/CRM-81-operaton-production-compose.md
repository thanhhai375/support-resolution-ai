# CRM-81 — Production Docker Compose with Operaton

## Start the complete stack

Run from the repository root (the directory containing `docker-compose.yml`):

```bash
cp .env.example .env
# Edit .env and replace every example password/secret.
docker compose up -d --build
```

This single command builds and starts PostgreSQL, the one-shot schema initializer,
Operaton, FastAPI, and the Nginx-served React frontend.

## Service endpoints

| Service | Internal Docker address | Host address |
|---|---|---|
| PostgreSQL | `db:5432` | `localhost:${POSTGRES_PORT}` |
| Operaton REST | `http://operaton:8080/engine-rest` | `http://localhost:${OPERATON_PORT}/engine-rest` |
| Backend | `http://backend:8000` | `http://localhost:${BACKEND_PORT}` |
| Frontend | `http://frontend:80` | `http://localhost:${FRONTEND_PORT}` |

The backend must use the Docker service DNS names (`db` and `operaton`), not
`localhost`. Port 8088 is the host-published Operaton port; containers communicate
with Operaton on port 8080 over the private Compose network.

## Startup order

1. `db` becomes healthy (`pg_isready`).
2. `db-init` applies `docs/database/schema.sql` and exits successfully.
3. `operaton` becomes healthy through `/engine-rest/engine`.
4. `backend` starts after both prerequisites, runs its migrations, and deploys
   `camunda/ticket-triage.bpmn` to Operaton during application startup.
5. `frontend` starts after the backend health check passes. Nginx proxies `/api/`
   requests to `backend:8000` on the internal network.

## Useful commands

```bash
docker compose ps
docker compose logs -f db db-init operaton backend frontend
docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://operaton:8080/engine-rest/engine').read().decode())"
docker compose down
```

To remove database data as well (destructive):

```bash
docker compose down -v
```

## Production notes

- The production backend image contains the backend code and BPMN file; it has no
  source-code bind mount and does not run Uvicorn `--reload`.
- Keep `.env` out of version control. Use strong unique credentials and pin
  `OPERATON_IMAGE` to an approved release tag or digest before production rollout.
- PostgreSQL data is persisted in the named `pgdata` volume.
