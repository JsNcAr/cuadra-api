# Deploying the API

For a Linux server with systemd, Caddy, PostgreSQL with PostGIS, and
[uv](https://docs.astral.sh/uv/). Not yet tried on a real server.

Accounts, folders, ports and the host name are yours to choose. Nothing assumes
them.

## Settings

| Where | What |
|---|---|
| `deploy/deploy.env` | account, folders, port and host name, for the service and Caddy files |
| the API's env file | database, removal contact, rate limit, where files are served |

```sh
cp deploy/deploy.env.example deploy/deploy.env    # then edit every value
python3 scripts/render_deploy.py                  # writes deploy/build/
set -a; . deploy/deploy.env; set +a               # for the commands below
```

## Once

Create the account and folders, and clone the code into `CUADRA_APP_DIR`:

```sh
id "$CUADRA_USER" || sudo useradd --system "$CUADRA_USER"
sudo mkdir -p "$CUADRA_APP_DIR" "$CUADRA_RELEASES_DIR" "$(dirname "$CUADRA_API_ENV_FILE")"
sudo chown "$CUADRA_USER": "$CUADRA_APP_DIR" "$CUADRA_RELEASES_DIR"
sudo -u "$CUADRA_USER" git clone https://github.com/JsNcAr/cuadra-api "$CUADRA_APP_DIR"
```

Create the database. PostGIS must be installed for your PostgreSQL version:

```sh
sudo -u postgres createuser cuadra --pwprompt
sudo -u postgres createdb cuadra_api --owner cuadra
sudo -u postgres psql cuadra_api -c "CREATE EXTENSION postgis"
```

Write the file at `CUADRA_API_ENV_FILE`, readable by root only (`chmod 600`):

```sh
CUADRA_API_DATABASE_URL=postgresql://cuadra:PASSWORD@127.0.0.1:5432/cuadra_api
CUADRA_API_CONTACT=ADDRESS_FOR_REMOVAL_REQUESTS
# CUADRA_API_FILES_URL=/files
# CUADRA_API_RATE_LIMIT=60/minute
```

Copy `deploy/deploy.env` to the clone, then:

```sh
cd "$CUADRA_APP_DIR"
sudo -u "$CUADRA_USER" uv sync --locked --no-default-groups --group api
sudo -u "$CUADRA_USER" python3 scripts/render_deploy.py
sudo cp deploy/build/cuadra-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cuadra-api
```

Import `deploy/build/Caddyfile` from your Caddy configuration, validate it and
reload Caddy. If the website is served on the same host name, import
[its site file](https://github.com/JsNcAr/cuadra-web/blob/main/docs/DEPLOY.md)
instead: it serves the API and the release files too.

## Publish a release

From home, after reviewing it:

```sh
rsync -a data/releases/bogota-2027-01 SERVER:RELEASES_DIR/
```

On the server, with `deploy/deploy.env` loaded as above:

```sh
cd "$CUADRA_APP_DIR"
sudo cat "$CUADRA_API_ENV_FILE" | sudo -u "$CUADRA_USER" sh -c \
    'set -a; . /dev/stdin; .venv/bin/python -m cuadra.api import "$1"' \
    sh "$CUADRA_RELEASES_DIR"
curl -s "http://127.0.0.1:$CUADRA_API_PORT/health"
```

The import also writes `latest.json` in the releases folder, which tells the
website which release to read.

Requests keep being answered during the import. To go back, move the newer
release out of the folder and import again.

## Update the code

```sh
cd "$CUADRA_APP_DIR"
sudo -u "$CUADRA_USER" git pull
sudo -u "$CUADRA_USER" uv sync --locked --no-default-groups --group api
sudo systemctl restart cuadra-api
```

If `deploy/` changed, render again and copy the files as under "Once".

## Check after the first deploy

The rate limit must count real clients, not the proxy. From two networks, the
`429` of one must not affect the other.
