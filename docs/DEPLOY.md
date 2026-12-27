# Deploying the API

For a Linux server with Caddy, PostgreSQL with PostGIS, and
[uv](https://docs.astral.sh/uv/). Not yet tried on a real server.

## Once

```sh
sudo useradd --system --home /srv/cuadra cuadra
sudo -u postgres createuser cuadra --pwprompt
sudo -u postgres createdb cuadra_api --owner cuadra
sudo -u postgres psql cuadra_api -c "CREATE EXTENSION postgis"
sudo mkdir -p /srv/cuadra/releases /etc/cuadra
sudo git clone https://github.com/JsNcAr/cuadra-api /srv/cuadra/cuadra-api
sudo chown -R cuadra: /srv/cuadra
```

`/etc/cuadra/api.env`, readable by root only (`chmod 600`):

```sh
CUADRA_API_DATABASE_URL=postgresql://cuadra:PASSWORD@127.0.0.1:5432/cuadra_api
CUADRA_API_CONTACT=ADDRESS_FOR_REMOVAL_REQUESTS
```

```sh
cd /srv/cuadra/cuadra-api
sudo -u cuadra uv sync --locked --no-default-groups --group api
sudo cp deploy/cuadra-api.service /etc/systemd/system/
sudo systemctl enable --now cuadra-api
```

Add [deploy/Caddyfile](../deploy/Caddyfile) to the site's block and reload Caddy.

## Publish a release

From home, after reviewing it:

```sh
rsync -a data/releases/bogota-2027-01 SERVER:/srv/cuadra/releases/
```

On the server:

```sh
cd /srv/cuadra/cuadra-api
sudo -u cuadra sh -c 'set -a; . /dev/stdin; .venv/bin/python -m cuadra.api \
    import /srv/cuadra/releases' < <(sudo cat /etc/cuadra/api.env)
curl -s http://127.0.0.1:8000/health
```

Requests keep being answered during the import. To go back, move the newer
release out of the directory and import again.

## Update the code

```sh
cd /srv/cuadra/cuadra-api
sudo -u cuadra git pull
sudo -u cuadra uv sync --locked --no-default-groups --group api
sudo systemctl restart cuadra-api
```

## Check after the first deploy

The rate limit must count real clients, not Caddy. From two networks, the
`429` of one must not affect the other.
