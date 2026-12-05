# IDC IPTV Editor — Docker

The same editor code runs as a Home Assistant add-on or standalone Docker
container. Docker stores editable data in the mounted `./data` directory.

## Prepare

```sh
cd IDC-IPTV-Editor
cp .env.example .env
nano .env
```

Set `IDC_LOGIN`, `IDC_PASSWORD` and a strong `HTTP_PASSWORD`. Do not publish
`.env` or commit real credentials.

Create `data/www/idc_template.m3u` and place your manually maintained source
playlist there. The source is rewritten only after clicking **Apply changes**.

## Start

```sh
docker compose up -d --build
docker compose logs -f
```

Open <http://127.0.0.1:8098>. The browser asks for the HTTP credentials from
`.env`. The generated playlist is `data/www/idc_tv.m3u`.

## Persistent data

- `data/www/idc_template.m3u` — source playlist
- `data/www/idc_tv.m3u` — generated playlist
- `data/www/idc_logos/` — uploaded logos
- `data/options.json` and editor metadata — IDC settings and channel edits

Update with `git pull` followed by `docker compose up -d --build`. The mounted
data directory remains in place.

## Network security

Compose binds the web port to localhost by default. For access from another
computer, use an HTTPS reverse proxy with authentication or deliberately bind
to a trusted LAN address. Do not expose port 8098 directly to the public
Internet. Basic Authentication does not encrypt traffic; use HTTPS on untrusted
networks.

The repository workflow is configured to publish
`ghcr.io/bieskholodov/idc-iptv-editor:latest` after a successful main-branch
build. Until the first successful workflow run, use the local build command.
