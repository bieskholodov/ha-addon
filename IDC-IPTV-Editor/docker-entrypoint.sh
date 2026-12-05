#!/bin/sh
set -eu
mkdir -p /data /data/www /data/www/idc_logos
if [ "${IDC_STANDALONE:-0}" = "1" ]; then
  python3 - <<'PY'
import json, os
from pathlib import Path
path = Path("/data/options.json")
options = {
    "host": os.environ.get("IDC_HOST", "iptvn.idc.md"),
    "login": os.environ.get("IDC_LOGIN", ""),
    "password": os.environ.get("IDC_PASSWORD", ""),
    "interval": int(os.environ.get("IDC_INTERVAL", "60")),
    "source_playlist": os.environ.get("SOURCE_PLAYLIST", "www/idc_template.m3u"),
    "output_playlist": os.environ.get("OUTPUT_PLAYLIST", "www/idc_tv.m3u"),
}
tmp = path.with_suffix(".tmp")
tmp.write_text(json.dumps(options, ensure_ascii=False, indent=2), encoding="utf-8")
os.chmod(tmp, 0o600)
tmp.replace(path)
PY
fi
exec "$@"
