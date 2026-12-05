# IDC IPTV Editor — Docker

## Prepare

```sh
cd IDC-IPTV-Editor
cp .env.example .env
nano .env
```

Set `IDC_LOGIN`, `IDC_PASSWORD` and a strong `HTTP_PASSWORD` to protect
the editor interface and API. Keep `.env` private.

Create `data/www/idc_template.m3u` and put your manually maintained source
playlist there. The source is rewritten only after clicking **Apply changes**.

## Start

```sh
docker compose up -d --build
docker compose logs -f
```

Open the editor at `http://IP_СЕРВЕРА:8098`; it remains protected by the
HTTP credentials from `.env`.

## IPTV playlist without a password

The generated file is `data/www/idc_tv.m3u`. TVs, set-top boxes and IPTV
players can load it without HTTP Basic Auth at:

```
http://IP_СЕРВЕРА:8098/playlist.m3u
```

Custom logos under `/idc_logos/` are also publicly readable so IPTV players
can display them. The editor interface and API remain password-protected.

Docker listens on all interfaces by default (`BIND_IP=0.0.0.0`). Set
`BIND_IP=127.0.0.1` to restrict access to the Docker host. Do not forward
port 8098 from your router to the public Internet; use a VPN or HTTPS reverse
proxy for remote access.

## Persistent data

- `data/www/idc_template.m3u` — source playlist
- `data/www/idc_tv.m3u` — generated playlist
- `data/www/idc_logos/` — uploaded logos
- `data/options.json` and editor metadata — IDC settings and channel edits

Update with `git pull` followed by `docker compose up -d --build`. The mounted
data directory remains in place.
