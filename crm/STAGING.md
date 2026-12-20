# Isolated CRM Staging

This stack verifies Dev changes on an **empty** site named `crm-staging.local`. It never
imports Production data, connects to LeadOps, starts a scheduler/worker, or changes the
public Caddy configuration.

## Isolation

- Image: `leadops-crm-staging:user-admin-v1` (the Production tag is never changed).
- Network: `leadops-crm-staging-network`.
- Volumes: `leadops-crm-staging-{sites,db-data,redis-queue-data}`.
- MariaDB and both Redis services are private to the Staging network.
- The only published port is `127.0.0.1:18080`.
- Email is muted and scheduler is disabled. No synthetic website is contacted.
- Socket.IO is not deployed; the browser may log connection errors for port 9000,
  while workflow forms and REST APIs remain fully usable without that worker.
- Only synthetic users and leads under `.invalid` / `@crm-staging.local` are created.

## Create a fresh environment

Run from the repository root on the intended Staging host, with Docker privileges
available through `sudo -n`.

1. Copy `crm/staging.env.example` to `.env.crm-staging` and replace every password
   with a newly generated, independent secret. Set mode `0600`. The real file is
   ignored by `.env.*` and must never be committed.
2. Build the Staging-only image:

   ```sh
   sudo docker build -t leadops-crm-staging:user-admin-v1 \
     -f crm/Dockerfile.staging crm
   ```

3. Validate Compose, then start only the backend dependencies (not the frontend yet):

   ```sh
   sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml config --quiet
   sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml up -d backend
   ```

4. Create the empty site once through a one-off container. The install script reads
   generated passwords from its container environment; secrets are not placed on the
   host command line. It refuses to overwrite an existing site.

   ```sh
   sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml run --rm --no-deps \
     --entrypoint "" --env-from-file .env.crm-staging -v "$PWD/crm:/tmp/leadops-staging:ro" backend \
     env/bin/python /tmp/leadops-staging/create_staging_site.py
   ```

5. Bootstrap controlled fields, operational role profiles, statuses and additive
   Select options, then open the loopback-only frontend:

   ```sh
   sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml run --rm --no-deps \
     --entrypoint "" -v "$PWD/crm:/tmp/leadops-staging:ro" backend \
     env/bin/python /tmp/leadops-staging/bootstrap_staging.py --site crm-staging.local
   sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml up -d frontend
   ```

   `bootstrap_staging.py` refuses any other site and refuses to initialize a nonempty
   lead table, so run it before creating any leads. Select options are additive;
   the stored historical `پاسخ نداد` option
   remains available even though new contact actions have their own result lists.

## Tests

Run the static checks without a database, and the integration checks with generated
Staging passwords passed to a one-off container:

```sh
sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml run --rm --no-deps \
  --entrypoint "" -v "$PWD/crm:/tmp/leadops-staging:ro" backend \
  env/bin/python /tmp/leadops-staging/tests/test_crm_sales_workflow_static.py
sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml run --rm --no-deps \
  --entrypoint "" --env-from-file .env.crm-staging -v "$PWD/crm:/tmp/leadops-staging:ro" backend \
  env/bin/python /tmp/leadops-staging/tests/test_crm_sales_workflow_integration.py
```

The integration suite verifies all requested results, action-specific validation,
future follow-ups/tasks, manager referrals, server-side role restrictions, historic
negotiation values, API persistence, and preservation of direct manager rechecks.
It creates synthetic test records but no Production records.

The user-administration page has its own pair: static checks for the role catalog, the
history schema and the shipped files, and integration checks that create seven synthetic
`ua-*@crm-staging.local` accounts and remove them afterwards. It is also the suite that
installs the `CRM User Access Log` DocType on first use, as Production will, because no
`bench migrate` runs there.

```sh
sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml run --rm --no-deps \
  --entrypoint "" -v "$PWD/crm:/tmp/leadops-staging:ro" backend \
  env/bin/python /tmp/leadops-staging/tests/test_user_admin_static.py
sudo docker compose --env-file .env.crm-staging -f compose.crm-staging.yml run --rm --no-deps \
  --entrypoint "" -v "$PWD/crm:/tmp/leadops-staging:ro" backend \
  env/bin/python /tmp/leadops-staging/tests/test_user_admin_integration.py
```

## Local access

Establish an SSH tunnel to the Staging host, for example:

```sh
ssh -L 18080:127.0.0.1:18080 <staging-host>
```

Open `http://crm-staging.local:18080` and map that hostname to `127.0.0.1` locally.
The stack does not expose a public DNS name or Production credentials.

## Production boundary

This directory and Compose stack do not perform a Production migration. Rebuilding
or tagging `snapp/frappe-crm:v1.86.0-leadops83`, restarting Production services,
importing its database, and changing public routes are deliberately out of scope.
Any future Production deployment requires a separate review and approval.
