# Safe development protocol

## Boundaries

- Production: `/opt/leadops`, the `leadops` Compose project, its existing PostgreSQL volume, and its public Caddy routes.
- Development: `/opt/leadops-dev`, the `leadops-staging` Compose project, and new staging-only resources.
- Other applications on the host, including CRM and In-Sight, are out of scope unless explicitly requested.
- Never edit production files, restart production containers, or use production credentials to test a development change.

## Workflow

1. Make changes in `/opt/leadops-dev` on a feature branch.
2. Keep `.env.staging`, exports, personal data, backups, and credentials out of Git.
3. Keep `ENABLE_BACKGROUND_PIPELINES=false` and CRM credentials blank.
4. Run syntax checks and focused tests. Inspect the diff before committing.
5. Push the feature branch and review it on GitHub.
6. Merge only after the change works in isolated staging.
7. Promote an exact reviewed commit to production only after explicit approval.

## First staging run

The first run creates an empty database. It does not restore or connect to production data.

```bash
cd /opt/leadops-dev
cp .env.example .env.staging
# Replace all placeholders with new random staging values.
chmod 600 .env.staging
docker compose --project-name leadops-staging --env-file .env.staging -f compose.staging.yml up -d --build
docker compose --project-name leadops-staging --env-file .env.staging -f compose.staging.yml ps
curl http://127.0.0.1:18000/health
```

The `/.env.staging` file is ignored by Git. The port is bound to loopback only; use an SSH tunnel for browser access. Do not add a public Caddy route until the staging UI and authentication have been tested.

## Production opt-in

The development safeguard defaults background work to off. When this code is later reviewed and promoted, production's private environment must explicitly include:

```dotenv
ENABLE_BACKGROUND_PIPELINES=true
```

This is a deployment prerequisite, not a change to make in the development environment.

## Rollback

A staging failure can be removed without touching production:

```bash
docker compose --project-name leadops-staging --env-file .env.staging -f compose.staging.yml down
```

Do not add `--volumes` unless deletion of the isolated staging database is explicitly intended. Never run this command against the production Compose project.
