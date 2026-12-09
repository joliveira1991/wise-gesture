# Wise Gesture

Plan thoughtful gifts locally. Use **People** to record likes, brands and private notes, then use **Occasions** to create an occasion, search for ideas, explicitly save selected gifts, mark purchases and complete the occasion. Searches do not automatically add gifts. Completed occasions and their gift lists are retained; the app does not purchase products.

## Quick start

Install Docker Engine with Compose (`docker compose` or `docker-compose`), GNU Make, Python 3.11+, Node.js 20 or 22, and npm. Ensure the Docker daemon is running and ports `127.0.0.1:8080` and `127.0.0.1:8000` are free. Python and Node are needed by `make setup` and `make test`; the app itself runs in Docker.

```sh
make setup
```

Edit the generated `.env`: replace `POSTGRES_PASSWORD` with a strong, unique password. To enable product search and ranking, set `BRAVE_API_KEY` and `OPENAI_API_KEY`. Create an OpenAI API key at [platform.openai.com/api-keys](https://platform.openai.com/api-keys); API usage requires an OpenAI API account with billing enabled. `OPENAI_MODEL` defaults to `gpt-4o-mini`; change it if you want to use another model available to your API account. Provider usage may incur costs. Do not commit or share `.env`.

```sh
make up       # build and start in the background
make logs     # follow logs; Ctrl-C stops following
make down     # stop the app
```

Open <http://localhost:8080/people> or <http://localhost:8080/occasions>. For a foreground development run, use `make dev` (Ctrl-C stops the stack). `make test` runs backend tests and builds the frontend; `make build` builds the Docker images. Run `make help` to see the targets.

The app starts without provider credentials, but search reports an error. Credentials are passed to the API, not the browser. The app has no authentication or authorization and is intended for a trusted local machine only; do not expose it to the network.

## Docker configuration

`make setup` creates `.env` from `.env.example` only if no `.env` already exists, creates the PostgreSQL data directory, and installs the local Python and frontend dependencies. It does not overwrite your configuration. `.env` is ignored by Git.

| Variable | Purpose |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` | Initial database user, database name and password. Changing these after initialization does not update the existing database or its credentials. |
| `POSTGRES_DATA_DIR` | Host bind-mount directory for PostgreSQL, default `./data/postgres`. Create the configured directory before starting. |
| `BRAVE_API_KEY` | Brave Search subscription token. |
| `OPENAI_API_KEY` | OpenAI API key used only by the backend to rank product candidates. |
| `OPENAI_MODEL` | OpenAI model ID, default `gpt-4o-mini`; it must be available to your API account. |
| `RETAILER_DOMAINS` | Comma-separated retailer domains searched by Brave. In `.env`, the value may span lines inside single quotes. Replace the placeholder examples in `.env.example` with your own retailers. Amazon must not be added here; Amazon links are only accepted when pasted manually. |

PostgreSQL data lives under `./data/postgres` by default, outside the container, and survives `make down`. The bind-mount directory must be writable by the PostgreSQL container user. On Linux, if initialization reports a permissions error, grant access to the image's UID/GID (typically `999:999`) rather than making it world-writable. Docker Desktop must be allowed to share the host directory.

Useful diagnostic commands:

The Make targets automatically use `docker compose` when available, otherwise `docker-compose`. For the direct Compose commands in this guide, use your installed command (replace `docker compose` with `docker-compose` when needed).

```sh
docker compose config -q
docker compose ps
docker compose logs api
curl -fsS http://localhost:8000/api/health
```

The health endpoint should return `{"status":"ok"}`. The API may still be applying migrations when startup returns; retry the health check if it fails immediately. The portal and API bind to localhost; PostgreSQL has no published port. Deleting the host data directory permanently deletes the database. Protect it and your backups; the app does not encrypt them.

## Migrations, backup and restore

The API container runs `alembic upgrade head` before starting, including on subsequent starts. Back up before upgrading. Alembic stores its migration revision in the database; a restored database receives any newer migrations when the API starts.

Make a logical backup while the services are running. Do not copy a running PostgreSQL data directory. This file contains personal data:

```sh
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$HOME/wise-gesture.dump"
```

To restore, stop the API and back up the current database first. Restore into a **new empty database** on a PostgreSQL server of the same major version, then verify the restored data before switching to it:

```sh
docker compose stop api
docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" wisegesture_restore'
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d wisegesture_restore --no-owner' < "$HOME/wise-gesture.dump"
```

After verification, change `POSTGRES_DB` to `wisegesture_restore` in `.env`, then run `docker compose up -d --force-recreate db api portal` to apply the new configuration and migrations and reconnect the portal. Starting PostgreSQL with an existing data directory does not create a database from changed environment variables. Protect and independently test backups.

## Native development (advanced)

These commands use SQLite for local development; they do not exercise PostgreSQL or Compose. Run from the repository root in two terminals. The SQLite database is `backend/wise-gesture.db` by default and is retained between restarts.

Terminal 1, install the backend and prepare its database:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd backend
../.venv/bin/python -m alembic upgrade head
PORTAL_ORIGIN=http://localhost:5173 ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For live searches, make `BRAVE_API_KEY` and `OPENAI_API_KEY` available in terminal 1's environment before starting the API, using your preferred secure secret manager. Optionally set `OPENAI_MODEL` and `RETAILER_DOMAINS`. Unlike Compose, the native API does **not** automatically load the repository's `.env`. Avoid pasting secrets into shell history. `DATABASE_URL` overrides the default SQLite database; if it is unset and `POSTGRES_HOST` is set, the API instead uses the PostgreSQL environment variables.

Terminal 2, from the repository root:

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --strictPort
```

Open <http://localhost:5173>. Vite proxies `/api` to `http://localhost:8000`. If the development API uses a different address, set `API_PROXY_TARGET` when starting Vite; if the portal uses a different origin, set `PORTAL_ORIGIN` for the API to match it. Stop each process with Ctrl-C.

## Test details

`make test` runs these commands from the repository root after `make setup`:

```sh
(cd backend && ../.venv/bin/python -m pytest -q)
(cd frontend && npm run build)
```

The backend tests use isolated SQLite databases and mocked provider responses; they cover migrations and core workflow behavior but do not validate PostgreSQL, Docker persistence, live provider authentication, real search results or retailer pages. The frontend command type-checks and builds the portal.

For an end-to-end check, start the Compose app as above, create a person with likes or brands and an occasion, and request suggestions. Verify that search results do not appear in the gift list until explicitly added. Add a suggestion, request more, mark a saved gift purchased, and complete the occasion. With credentials configured, inspect each source URL and confirm shortfalls are reported rather than filled with invented products. To check persistence, run `docker compose restart`, reopen the occasion and verify its completed state and saved gifts. This live search sends data to the providers and may incur costs.

## Search, privacy and limitations

OpenAI receives preferences, brands, age and life phase, plus candidate titles, descriptions and URL paths, but not the name or private notes. It first proposes concrete product search phrases; Brave then receives those phrases (derived from preferences, brands and age), retailer domains and Portugal targeting, but not the name or notes. Both providers receive data outside your machine and may retain it under their own policies or incur charges. Avoid entering sensitive information in preferences or brands.

To show a product image and price, the API also fetches the candidate pages directly from the allowlisted retailers (HTTPS only, redirects limited to the allowlist) and reads their product data. Some retailers block automated requests; those suggestions may have no price or may use Brave's thumbnail. Your browser loads product images directly from the retailer or Brave's image CDN, which can see your IP address.

You can also paste a product link (from your retailer domains or an Amazon store) to add it yourself. The API reads Shopify's public product data or the page's structured data for the name, image and price; if the shop blocks automated access, fill those in manually. Only https links on those domains are accepted.

Brave searches a configurable allowlist of Portuguese retailer domains; review this list for your needs. Amazon domains are excluded by default and only included when explicitly enabled for a search. Suggestions are individual product pages (listing and category pages are filtered out where the page can be inspected), not verified offers: the displayed price is the one found on the page when searched, and the application cannot guarantee product identity, Portuguese delivery, current price, or stock. Check the linked retailer page. The AI selects only from validated search results; if fewer than ten suitable new results are available, the app reports the shortfall. No provider fallback is used. Network, provider, authentication and entitlement errors are reported in the portal.
