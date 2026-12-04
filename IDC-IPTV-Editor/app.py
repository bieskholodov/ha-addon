#!/usr/bin/env python3
"""Local M3U editor for Home Assistant add-on. Never modifies the source playlist."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

LOG = logging.getLogger("idc_iptv_editor")
DATA_DIR = Path("/data")
OPTIONS_FILE = DATA_DIR / "options.json"
EDITS_FILE = DATA_DIR / "channel_edits.json"
SHARE_DIR = Path("/share")
PORT = int(os.environ.get("PORT", "8099"))

INDEX_HTML = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IDC IPTV Editor</title>
<style>
:root{color-scheme:dark;--bg:#111827;--panel:#1f2937;--line:#374151;--text:#f3f4f6;--muted:#9ca3af;--accent:#60a5fa}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px system-ui, sans-serif}
header{padding:20px 24px;background:#0b1220;border-bottom:1px solid var(--line)}h1{font-size:22px;margin:0 0 6px}.muted{color:var(--muted);font-size:13px}
main{padding:20px;max-width:1500px;margin:auto}.toolbar{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px;align-items:center}
input,button{font:inherit;border-radius:8px;border:1px solid var(--line);padding:9px 11px;background:#111827;color:var(--text)}
input{min-width:120px;width:100%}button{cursor:pointer;background:#263449}button.primary{background:#2563eb;border-color:#2563eb}
#search{max-width:360px}#status{margin:8px 0 14px;color:var(--muted)}
.tablewrap{overflow:auto;border:1px solid var(--line);border-radius:10px}table{border-collapse:collapse;width:100%;min-width:1100px;background:var(--panel)}th,td{padding:9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}th{position:sticky;top:0;background:#172033;z-index:1;font-size:12px;color:#cbd5e1}td.num{width:44px;color:var(--muted)}td.logo{width:62px}td.logo img{width:42px;height:30px;object-fit:contain}td input{min-width:100px}td input.title{min-width:180px}td input.desc{min-width:180px}td input.group{min-width:130px}td input.logo-url{min-width:170px}.actions{white-space:nowrap}.actions button{padding:5px 8px;margin:1px}.hiddenrow{opacity:.55}.check{text-align:center}.check input{width:auto;min-width:auto}
@media(max-width:650px){main{padding:10px}header{padding:16px}}
</style></head><body>
<header><h1>IDC IPTV Editor</h1><div class="muted">Редактирование локального M3U · исходный файл не изменяется</div></header>
<main><div class="toolbar"><input id="search" placeholder="Поиск по названию, группе, описанию…"><button id="reload">Перечитать исходный файл</button><button class="primary" id="save">Сохранить готовый M3U</button></div>
<div id="status">Загрузка каналов…</div><div class="tablewrap"><table><thead><tr><th>№</th><th>Логотип</th><th>Название</th><th>Описание</th><th>Группа</th><th>tvg-id</th><th>Скрыть</th><th>Порядок</th></tr></thead><tbody id="rows"></tbody></table></div>
<p class="muted">Правки сохраняются отдельно. Скрытые каналы не попадут в итоговый M3U. Перетаскивание не требуется — используйте стрелки порядка.</p></main>
<script>
let channels=[]; let sourceInfo={};
const base=location.pathname.replace(/\/?$/,'/');
const api=(path,opts={})=>fetch(base+'api/'+path,opts);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function status(s){document.getElementById('status').textContent=s}
function field(c,k,cls=''){return '<input class="'+cls+'" data-id="'+c.id+'" data-key="'+k+'" value="'+esc(c[k]||'')+'">'}
function render(){
 const q=document.getElementById('search').value.toLowerCase();
 const tbody=document.getElementById('rows'); tbody.innerHTML='';
 channels.forEach((c,i)=>{
  if(q&&!([c.title,c.description,c.group,c.tvg_id].join(' ').toLowerCase().includes(q)))return;
  const tr=document.createElement('tr'); if(c.hidden)tr.className='hiddenrow';
  tr.innerHTML='<td class="num">'+(i+1)+'</td><td class="logo">'+(c.logo?'<img loading="lazy" src="'+esc(c.logo)+'" onerror="this.style.visibility=\'hidden\'">':'')+'</td>'+
   '<td>'+field(c,'title','title')+'</td><td>'+field(c,'description','desc')+'</td><td>'+field(c,'group','group')+'</td><td>'+field(c,'tvg_id')+'</td>'+
   '<td class="check"><input type="checkbox" data-id="'+c.id+'" data-key="hidden" '+(c.hidden?'checked':'')+' aria-label="Скрыть канал"></td>'+
   '<td class="actions"><button data-move="-1" data-id="'+c.id+'" title="Выше">↑</button><button data-move="1" data-id="'+c.id+'" title="Ниже">↓</button></td>';
  tbody.appendChild(tr);
 });
}
function collect(){
 document.querySelectorAll('[data-id][data-key]').forEach(el=>{
  const c=channels.find(x=>x.id===el.dataset.id);if(!c)return;
  c[el.dataset.key]=el.type==='checkbox'?el.checked:el.value;
 });
}
document.getElementById('rows').addEventListener('change',e=>{collect();if(e.target.dataset.key==='hidden')render()});
document.getElementById('rows').addEventListener('input',e=>{if(e.target.dataset.key){const c=channels.find(x=>x.id===e.target.dataset.id);if(c)c[e.target.dataset.key]=e.target.value}});
document.getElementById('rows').addEventListener('click',e=>{
 const b=e.target.closest('[data-move]');if(!b)return;collect();
 const i=channels.findIndex(x=>x.id===b.dataset.id),j=i+Number(b.dataset.move);
 if(i<0||j<0||j>=channels.length)return;[channels[i],channels[j]]=[channels[j],channels[i]];render();
});
document.getElementById('search').addEventListener('input',render);
async function load(){
 status('Читаю исходный плейлист…');
 try{const r=await api('channels');const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка загрузки');
 channels=d.channels;sourceInfo=d;render();status('Каналов: '+channels.length+' · источник: '+d.source+' · результат: '+d.output);
 }catch(e){status('Ошибка: '+e.message)}
}
document.getElementById('reload').onclick=load;
document.getElementById('save').onclick=async()=>{
 collect();status('Сохраняю правки и создаю выходной M3U…');
 try{const r=await api('save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({channels})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка сохранения');status('Готово: '+d.output+' · каналов в плейлисте: '+d.exported+' · скрыто: '+d.hidden);
 }catch(e){status('Ошибка сохранения: '+e.message)}
};
load();
</script></body></html>"""

def read_options() -> dict:
    try:
        data = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}

def safe_share_path(value: str, default: str) -> Path:
    raw = Path(value or default)
    path = raw if raw.is_absolute() else SHARE_DIR / raw
    resolved = path.resolve()
    root = SHARE_DIR.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("Пути должны находиться внутри /share")
    return resolved

def paths() -> tuple[Path, Path]:
    opts = read_options()
    source = safe_share_path(str(opts.get("source_playlist", "/share/idc_source.m3u")), "/share/idc_source.m3u")
    output = safe_share_path(str(opts.get("output_playlist", "/share/idc_custom.m3u")), "/share/idc_custom.m3u")
    if source == output:
        raise ValueError("Исходный и выходной файлы должны быть разными")
    return source, output

def read_edits() -> dict:
    try:
        data = json.loads(EDITS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}

def parse_attr(extinf: str, name: str) -> str:
    match = re.search(r'(?:^|\s)' + re.escape(name) + r'="([^"]*)"', extinf, re.IGNORECASE)
    return match.group(1) if match else ""

def set_attr(extinf: str, name: str, value: str) -> str:
    escaped = value.replace("&", "&amp;").replace('"', "&quot;").replace("\r", " ").replace("\n", " ")
    pattern = re.compile(r'(?<!\S)' + re.escape(name) + r'="[^"]*"')
    replacement = f'{name}="{escaped}"'
    if pattern.search(extinf):
        return pattern.sub(lambda _: replacement, extinf, count=1)
    comma = extinf.find(",")
    if comma < 0:
        return extinf + " " + replacement
    return extinf[:comma].rstrip() + " " + replacement + extinf[comma:]

def set_title(extinf: str, title: str) -> str:
    comma = extinf.find(",")
    prefix = extinf if comma < 0 else extinf[:comma]
    return prefix + "," + title.replace("\r", " ").replace("\n", " ") if comma < 0 else prefix + "," + title.replace("\r", " ").replace("\n", " ")

def parse_playlist(path: Path) -> tuple[list[str], list[dict]]:
    if not path.is_file():
        raise FileNotFoundError(f"Исходный M3U не найден: {path}. Положите свой файл в /share и проверьте настройку.")
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    header = [lines[0] if lines and lines[0].startswith("#EXTM3U") else "#EXTM3U"]
    entries = []
    i = 1 if lines and lines[0].startswith("#EXTM3U") else 0
    while i < len(lines):
        if not lines[i].startswith("#EXTINF:"):
            if lines[i].strip() and lines[i].startswith("#") and lines[i] not in header:
                header.append(lines[i])
            i += 1
            continue
        block = [lines[i]]
        i += 1
        while i < len(lines) and not lines[i].startswith("#EXTINF:"):
            block.append(lines[i]); i += 1
        extinf = block[0]
        url_index = next((n for n, line in enumerate(block[1:], 1) if line.strip() and not line.startswith("#")), None)
        url = block[url_index].strip() if url_index is not None else ""
        title = extinf.split(",", 1)[1] if "," in extinf else ""
        tvg_id = parse_attr(extinf, "tvg-id")
        identity = hashlib.sha1((tvg_id + "|" + url).encode("utf-8")).hexdigest()[:16]
        entries.append({
            "id": identity, "title": title, "description": parse_attr(extinf, "description"),
            "group": parse_attr(extinf, "group-title"), "logo": parse_attr(extinf, "tvg-logo"),
            "tvg_id": tvg_id, "hidden": False, "url": url, "block": block,
            "url_index": url_index,
        })
    return header, entries

def load_channels() -> tuple[list[str], list[dict], Path, Path]:
    source, output = paths()
    header, entries = parse_playlist(source)
    edits = read_edits()
    for channel in entries:
        saved = edits.get(channel["id"], {})
        for key in ("title", "description", "group", "logo", "tvg_id", "hidden"):
            if key in saved:
                channel[key] = saved[key]
    saved_order = edits.get("__order__", [])
    if isinstance(saved_order, list):
        rank = {cid: n for n, cid in enumerate(saved_order)}
        entries.sort(key=lambda channel: rank.get(channel["id"], len(rank)))
    return header, entries, source, output

def export_playlist(header: list[str], channels: list[dict], output: Path) -> tuple[int, int]:
    visible = [c for c in channels if not c.get("hidden")]
    lines = list(header) or ["#EXTM3U"]
    for c in visible:
        block = list(c["block"])
        extinf = block[0]
        extinf = set_attr(extinf, "tvg-id", str(c.get("tvg_id", ""))) if c.get("tvg_id") else re.sub(r'(?<!\S)tvg-id="[^"]*"\s*', "", extinf)
        extinf = set_attr(extinf, "tvg-logo", str(c.get("logo", ""))) if c.get("logo") else re.sub(r'(?<!\S)tvg-logo="[^"]*"\s*', "", extinf)
        extinf = set_attr(extinf, "group-title", str(c.get("group", ""))) if c.get("group") else re.sub(r'(?<!\S)group-title="[^"]*"\s*', "", extinf)
        extinf = set_attr(extinf, "description", str(c.get("description", ""))) if c.get("description") else re.sub(r'(?<!\S)description="[^"]*"\s*', "", extinf)
        extinf = set_title(extinf, str(c.get("title", "")))
        block[0] = extinf
        lines.extend(block)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(output.suffix + ".tmp")
    tmp.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    tmp.replace(output)
    return len(visible), len(channels) - len(visible)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        LOG.info("%s - %s", self.address_string(), fmt % args)

    def send_json(self, status: int, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/")
        if path.endswith("/api/channels") or path == "/api/channels":
            try:
                header, channels, source, output = load_channels()
                public = [{k: c[k] for k in ("id", "title", "description", "group", "logo", "tvg_id", "hidden")} for c in channels]
                return self.send_json(200, {"channels": public, "source": str(source), "output": str(output)})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/health") or path == "/api/health":
            return self.send_json(200, {"ok": True})
        if path.endswith("/playlist.m3u"):
            try:
                _, output = paths()
                raw = output.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "audio/x-mpegurl; charset=utf-8")
                self.send_header("Content-Disposition", 'inline; filename="idc_custom.m3u"')
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
            except Exception as err:
                return self.send_json(404, {"error": str(err)})
            return
        if path in ("", "/") or path.endswith("/"):
            raw = INDEX_HTML.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw))); self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(raw); return
        # Ingress may append its own path prefix; serve the single-page UI for other GET paths.
        raw = INDEX_HTML.encode("utf-8")
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/")
        if not (path.endswith("/api/save") or path == "/api/save"):
            return self.send_json(404, {"error": "Неизвестный API endpoint"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 2 or length > 8_000_000:
                raise ValueError("Некорректный размер запроса")
            payload = json.loads(self.rfile.read(length))
            incoming = payload.get("channels")
            if not isinstance(incoming, list):
                raise ValueError("В запросе отсутствует список каналов")
            header, originals, source, output = load_channels()
            by_id = {c["id"]: c for c in originals}
            edits = read_edits()
            order = []
            for item in incoming:
                if not isinstance(item, dict) or item.get("id") not in by_id:
                    continue
                cid = item["id"]; order.append(cid)
                edit = {}
                for key in ("title", "description", "group", "logo", "tvg_id"):
                    value = item.get(key, by_id[cid][key])
                    if not isinstance(value, str) or len(value) > 2000:
                        raise ValueError("Некорректное значение поля " + key)
                    edit[key] = value
                edit["hidden"] = bool(item.get("hidden", False))
                edits[cid] = edit
            EDITS_FILE.parent.mkdir(parents=True, exist_ok=True)
            EDITS_FILE.write_text(json.dumps(edits, ensure_ascii=False, indent=2), encoding="utf-8")
            for c in originals:
                saved = edits.get(c["id"], {})
                for key in ("title", "description", "group", "logo", "tvg_id", "hidden"):
                    if key in saved: c[key] = saved[key]
            # Order is stored as a separate list; unknown/new channels are appended later.
            edits["__order__"] = order
            EDITS_FILE.write_text(json.dumps(edits, ensure_ascii=False, indent=2), encoding="utf-8")
            rank = {cid: n for n, cid in enumerate(order)}
            originals.sort(key=lambda c: rank.get(c["id"], len(rank)))
            exported, hidden = export_playlist(header, originals, output)
            return self.send_json(200, {"ok": True, "output": str(output), "exported": exported, "hidden": hidden})
        except Exception as err:
            LOG.exception("Failed to save playlist")
            return self.send_json(400, {"error": str(err)})

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SHARE_DIR.mkdir(parents=True, exist_ok=True)
    LOG.info("Starting IDC IPTV Editor on port %s", PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

if __name__ == "__main__":
    main()
