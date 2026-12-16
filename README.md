# LeadOps

Lead management, validation, taxonomy classification, and CRM synchronization for Snapp Pay.

This repository contains the application source and infrastructure configuration. It intentionally excludes production credentials, databases, lead exports, backups, and temporary migration files.

## Stack

- Python 3.12 / FastAPI
- PostgreSQL 16
- Caddy 2
- Docker Compose

## Important: isolated development

Development must run as a **separate Compose project**, with its own containers, networks, volumes, environment file, and port bindings. Never run the development configuration against the production database or under the production Compose project name.

The current production deployment remains in `/opt/leadops`. Development work is copied separately to `/opt/leadops-dev`. Nothing in this repository automatically deploys to production.

## Repository layout

```text
app/                 FastAPI application, dashboard, and operational utilities
ops/                 Database audits and explicit administrative tools
compose.staging.yml  Isolated staging application and database
Caddyfile            Reverse-proxy configuration for production only
docker-compose.yml   Production Compose definition; do not run for development
taxonomy.json        Mounted taxonomy definition
```

## Staging safety

1. Generate unique staging secrets. Never copy production `.env` values.
2. Use a new empty staging database. Do not import production leads without an approved anonymization process.
3. Keep `CRM_BASE_URL` empty initially. This prevents accidental changes to the production CRM.
4. Use a unique Compose project and resource prefix such as `leadops-staging`.
5. Do **not** compose the production `Caddyfile` into staging. It shares public hostnames and ports with production.
6. For the first health check, expose the application through an SSH tunnel rather than a public port.

Start only the isolated staging stack from a deployment directory containing a private `.env.staging`:

```bash
docker compose \
  --project-name leadops-staging \
  --env-file .env.staging \
  -f compose.staging.yml \
  up -d --build
```

The staging database is published only on `127.0.0.1`. The application is published on `127.0.0.1:18000` by default. Use an SSH tunnel for access:

```bash
ssh -L 18000:127.0.0.1:18000 leadops-colleague@SERVER
```

Then open `http://127.0.0.1:18000/admin` locally.

Background collectors and CRM synchronization are disabled by default with `ENABLE_BACKGROUND_PIPELINES=false`. Keep this setting false during development. Production must explicitly set it to `true` when promoted.

## Configuration

Copy `.env.example` to a private file **outside version control** and replace every placeholder. Required variables are:

- `DATABASE_URL`
- `POSTGRES_PASSWORD`
- `ADMIN_USER`
- `ADMIN_PASSWORD`
- `WORKER_TOKEN`

CRM settings can be blank for work that does not require CRM integration. Do not commit any actual credentials.

## Production files deliberately excluded

- `.env`, `.crm.env`, and every secret
- PostgreSQL volumes and SQLite databases
- Merchant contracts, CSV exports, and production backups
- `main.py.bak*`, `main.py.pre-*`, and other transient snapshots
- CRM configuration and other projects hosted on the same server

## Promotion to production

No automatic production deployment is configured. A release must be reviewed, tested in isolation, and explicitly approved. Before promotion:

1. Record the production Git revision and database backup status.
2. Review the diff and test results.
3. Verify configuration and database changes separately from application code.
4. Deploy a specific reviewed commit, not a mutable working directory.
5. Verify `/health`, authentication, and representative read-only workflows.
6. Keep a tested rollback procedure.

## Operational utilities

`ops/` contains tools that may update PostgreSQL or CRM. They are not tests to run against production. Read each script, use a staging database, and perform a dry run where supported. `ops/test_category_review_e2e.py` creates and deletes live CRM records and must never be used in staging while production CRM credentials are configured.
