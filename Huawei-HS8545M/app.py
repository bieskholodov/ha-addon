"""Standalone Huawei HS8545M monitor and control web application."""
from __future__ import annotations

import asyncio
import hashlib
import urllib.error
import urllib.request
import html
import json
import logging
import os
import re
import socket
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

LOG = logging.getLogger("huawei_hs8545m")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
OPTIONS_PATH = Path("/data/options.json")
STATE: dict = {"connected": False, "last_update": None, "error": "Waiting for first poll", "metrics": {}, "clients": [], "raw": {}}
STATE_LOCK = threading.Lock()
STOP = threading.Event()
COMMANDS = {
    "refresh": None,
    "reboot": "reboot",
    "led_on": "set led switch on",
    "led_off": "set led switch off",
}
PATTERNS = {
    "external_ip": re.compile(r"(?:TABLE_OF_IPV4IF|TABLE_OF_WAN_IPV4_ADDR)\s*#####.*?Address\s+((?:\d{1,3}\.){3}\d{1,3})", re.I | re.S),
    "cpu_percent": re.compile(r"CpuUsed\s*=\s*(\d+)\s*Percent", re.I),
    "memory_percent": re.compile(r"MemUsed\s*=\s*(\d+)\s*Percent", re.I),
    "rx_dbm": re.compile(r"RxPower\s*:\s*(-?\d+(?:\.\d+)?)", re.I),
    "tx_dbm": re.compile(r"TxPower\s*:\s*(-?\d+(?:\.\d+)?)", re.I),
    "optical_temperature_c": re.compile(r"Temperature\s*:\s*(\d+)", re.I),
    "optical_voltage": re.compile(r"Voltage\s*:\s*(\d+)", re.I),
}
MAC_RE = re.compile(r"(?<![0-9a-f])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f])", re.I)


def get_options() -> dict:
    try:
        data = json.loads(OPTIONS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


async def read_until(reader: asyncio.StreamReader, token: bytes, timeout: float = 5.0) -> bytes:
    buf = bytearray()
    deadline = asyncio.get_running_loop().time() + timeout
    while token not in buf:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            break
        try:
            chunk = await asyncio.wait_for(reader.read(1024), timeout=remaining)
        except asyncio.TimeoutError:
            break
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > 1_000_000:
            break
    return bytes(buf)


async def telnet_command(command: str) -> str:
    cfg = get_options()
    host = str(cfg.get("host", "")).strip()
    username = str(cfg.get("username", "")).strip()
    password = str(cfg.get("password", ""))
    port = int(cfg.get("port", 23))
    if not host or not username:
        raise RuntimeError("Configure router host and username in the add-on options.")
    reader = writer = None
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=8)
        await read_until(reader, b"Login:", 5)
        writer.write(username.encode("ascii", errors="strict") + b"\n")
        await writer.drain()
        await read_until(reader, b"Password:", 5)
        writer.write(password.encode("ascii", errors="strict") + b"\n")
        await writer.drain()
        auth = await read_until(reader, b"WAP>", 8)
        if b"WAP>" not in auth:
            raise RuntimeError("Router login failed: WAP> prompt was not received. Check credentials and Telnet access.")
        writer.write(command.encode("ascii") + b"\n")
        await writer.drain()
        response = await read_until(reader, b"WAP>", float(cfg.get("command_timeout", 8)))
        writer.write(b"logout\n")
        await writer.drain()
        return response.decode("utf-8", errors="replace")
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, RuntimeError):
                pass


async def collect() -> None:
    outputs = {}
    for key, command in (("sys", "display sysinfo"), ("wan", "display wan layer all"),
                         ("optic", "display optic"), ("mac", "display macaddress"),
                         ("dhcp", "display dhcp server user all")):
        outputs[key] = await telnet_command(command)
    combined = "\n".join(outputs[k] for k in ("sys", "wan", "optic"))
    metrics = {}
    for name, pattern in PATTERNS.items():
        match = pattern.search(combined)
        if match:
            value = match.group(1)
            try:
                number = float(value)
                if name == "optical_voltage" and number > 100:
                    number = round(number / 1000, 3)
                metrics[name] = int(number) if number.is_integer() else number
            except ValueError:
                metrics[name] = value
    # Only DHCP lease records represent clients. The MAC table also contains
    # bridge/ONT interfaces and must not be merged into the client list.
    clients_by_mac = {}
    dhcp = outputs["dhcp"]
    lease_re = re.compile(
        r"(?P<index>\d+)\s+(?P<interface>SSID\d+|LAN\d+)\s+"
        r"(?P<ip>(?:\d{1,3}\.){3}\d{1,3})\s+"
        r"(?P<hostname>\S+)\s+"
        r"(?P<mac>(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2})",
        re.I,
    )
    for match in lease_re.finditer(dhcp):
        mac = match.group("mac").lower().replace("-", ":")
        compact = mac.replace(":", "")
        if compact in ("000000000000", "ffffffffffff") or int(compact[:2], 16) & 1:
            continue
        hostname = match.group("hostname")
        clients_by_mac[mac] = {
            "mac": mac,
            "name": hostname if hostname not in ("--", "-") else mac.upper(),
            "ip": match.group("ip"),
            "interface": match.group("interface"),
        }
    clients = sorted(clients_by_mac.values(), key=lambda client: (client["interface"], client["ip"], client["mac"]))
    with STATE_LOCK:
        STATE.update(connected=True, last_update=datetime.now(timezone.utc).isoformat(),
                     error=None, metrics=metrics, clients=clients, raw=outputs)


def worker() -> None:
    while not STOP.is_set():
        try:
            asyncio.run(collect())
        except Exception as exc:
            LOG.warning("Router poll failed: %s", exc)
            with STATE_LOCK:
                STATE.update(connected=False, last_update=datetime.now(timezone.utc).isoformat(), error=str(exc))
        interval = max(30, min(3600, int(get_options().get("scan_interval", 60))))
        STOP.wait(interval)



def response_content_is_html(content_type: str) -> bool:
    return "text/html" in (content_type or "").lower()


def http_readonly_probe(host: str, port: int) -> dict:
    """Inspect known HTTP paths without credentials or state-changing requests."""
    base = "http://{}:{}".format(host, port)
    paths = ("/", "/login.asp", "/asp/GetRandCount.asp", "/getpage.gch", "/DevInfoGet.cgi")
    results = []
    seen_hashes = {}
    for path in paths:
        item = {"path": path, "status": None, "content_type": None, "sha256": None,
                "title": None, "classification": "unknown"}
        request = urllib.request.Request(base + path, headers={"User-Agent": "Huawei-HS8545M-Addon/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=4) as response:
                body = response.read(262144)
                item["status"] = response.status
                item["content_type"] = response.headers.get("Content-Type", "")
            digest = hashlib.sha256(body).hexdigest()
            item["sha256"] = digest
            previous = seen_hashes.get(digest)
            if previous:
                item["same_as"] = previous
            else:
                seen_hashes[digest] = path
            text = body.decode("utf-8", errors="replace")
            title = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
            if title:
                item["title"] = re.sub(r"\s+", " ", title.group(1)).strip()[:100]
            if path == "/asp/GetRandCount.asp" and re.fullmatch(r"\s*[0-9a-f]{32}\s*", text, re.I):
                item["classification"] = "rand-count endpoint responds"
            elif "Waiting..." in text and "top.location.replace" in text:
                item["classification"] = "generic redirect page; endpoint not confirmed"
            elif path == "/" and ("txt_Username" in text or "login.cgi" in text):
                item["classification"] = "Huawei login page"
            elif response_content_is_html(item["content_type"]):
                item["classification"] = "HTML response; API/data not confirmed"
            else:
                item["classification"] = "response received; inspect before use"
        except urllib.error.HTTPError as exc:
            item["status"] = exc.code
            item["classification"] = "HTTP error response"
        except (OSError, TimeoutError, ValueError) as exc:
            item["classification"] = "request failed: {}".format(type(exc).__name__)
        results.append(item)
    return {
        "base_url": base,
        "authenticated": False,
        "results": results,
        "note": "Unauthenticated GET checks only. No credentials, cookies, POST requests, or configuration changes were sent."
    }

def json_response(handler: BaseHTTPRequestHandler, status: int, data: object) -> None:
    body = json.dumps(data, ensure_ascii=False).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Huawei HS8545M</title>
<style>
:root{color-scheme:dark}body{font:16px system-ui,sans-serif;max-width:1050px;margin:2rem auto;padding:0 1rem;background:#101820;color:#edf2f7}
header,section{background:#1b2835;border:1px solid #344454;border-radius:14px;padding:1rem 1.2rem;margin:1rem 0}
h1{margin:.2rem 0}.muted{color:#aab8c6}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:.8rem}
.metric{background:#243647;border-radius:10px;padding:1rem}.value{font-size:1.6rem;font-weight:650;overflow-wrap:anywhere}
button{padding:.65rem .9rem;border:0;border-radius:8px;background:#2879c8;color:white;font-weight:600;cursor:pointer;margin:.25rem}
button.danger{background:#b83b43}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:.6rem;border-bottom:1px solid #344454;overflow-wrap:anywhere}
#notice{white-space:pre-wrap;color:#f4c97b}.ok{color:#7be0a1}.bad{color:#ff9b9b}
</style></head><body><header><h1>Huawei HS8545M</h1><p class="muted">Standalone router monitor · no Home Assistant integration required</p>
<div id="status">Connecting…</div><div class="muted" id="updated"></div></header>
<section><h2>Router metrics</h2><div class="grid" id="metrics"></div></section>
<section><h2>Connected devices</h2><div id="clients"></div></section>
<section><h2>Controls</h2><p>Reboot interrupts connectivity. Use only when intended.</p>
<button onclick="action('refresh')">Refresh now</button><button onclick="runDiagnostics()">Check protocols & read-only commands</button><button onclick="runHttpDiagnostics()">Inspect HTTP management (read-only)</button><button onclick="action('led_on')">Diagnostic LED on</button><button onclick="action('led_off')">Diagnostic LED off</button><button class="danger" onclick="reboot()">Reboot router</button>
<p id="notice"></p><div id="diagnostics"></div></section>
<script>
const labels={external_ip:'External IPv4',cpu_percent:'CPU usage',memory_percent:'Memory usage',rx_dbm:'Optical Rx',tx_dbm:'Optical Tx',optical_temperature_c:'Optical temperature',optical_voltage:'Optical voltage'};
const units={cpu_percent:'%',memory_percent:'%',rx_dbm:' dBm',tx_dbm:' dBm',optical_temperature_c:' °C',optical_voltage:' V'};
async function refresh(){try{let r=await fetch('api/status',{cache:'no-store'});let d=await r.json();
document.getElementById('status').innerHTML=d.connected?'<span class="ok">Connected</span>':'<span class="bad">Disconnected</span> · '+escapeHtml(d.error||'Waiting');
document.getElementById('updated').textContent='Last poll: '+(d.last_update||'not yet');
document.getElementById('metrics').innerHTML=Object.entries(labels).map(([k,l])=>'<div class="metric"><div class="muted">'+l+'</div><div class="value">'+(d.metrics[k]===undefined?'—':escapeHtml(String(d.metrics[k])+ (units[k]||'')))+'</div></div>').join('');
document.getElementById('clients').innerHTML=d.clients.length?'<table><thead><tr><th>Name</th><th>IP address</th><th>Interface</th><th>MAC address</th></tr></thead><tbody>'+d.clients.map(c=>'<tr><td>'+escapeHtml(c.name)+'</td><td>'+escapeHtml(c.ip||'—')+'</td><td>'+escapeHtml(c.interface||'—')+'</td><td>'+escapeHtml(c.mac)+'</td></tr>').join('')+'</tbody></table>':'<p class="muted">No clients detected yet.</p>';
}catch(e){document.getElementById('status').textContent='App API unavailable: '+e} }
function escapeHtml(s){return s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function action(name){let n=document.getElementById('notice');n.textContent='Sending command…';try{let r=await fetch('api/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:name})});let d=await r.json();n.textContent=d.message||d.error||'Done';if(name==='refresh')setTimeout(refresh,1000)}catch(e){n.textContent='Action failed: '+e}}
async function runDiagnostics(){
 const box=document.getElementById('diagnostics');box.textContent='Checking standard management ports and last read-only command results…';
 try{
  const r=await fetch('api/diagnostics',{cache:'no-store'});const d=await r.json();
  if(!r.ok){box.textContent=d.error||'Diagnostics failed';return}
  box.innerHTML='<h3>Protocol checks</h3><table><thead><tr><th>Protocol</th><th>Port</th><th>Result</th></tr></thead><tbody>'+
   d.protocols.map(p=>'<tr><td>'+escapeHtml(p.name)+'</td><td>'+p.port+'</td><td class="'+(p.reachable?'ok':'muted')+'">'+escapeHtml(p.detail)+'</td></tr>').join('')+
   '</tbody></table><p class="muted">'+escapeHtml(d.note)+'</p><h3>Read-only command evidence</h3>'+
   d.read_only_commands.map(c=>'<details><summary>'+escapeHtml(c.command)+' — '+(c.observed?'output captured':'no output')+'</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+escapeHtml(c.excerpt)+'</pre></details>').join('')+
   '<h3>System information</h3><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+escapeHtml(d.sysinfo||'No system information captured yet.')+'</pre>';
 }catch(e){box.textContent='Diagnostics failed: '+e}
}

async function runHttpDiagnostics(){
 const box=document.getElementById('diagnostics');box.textContent='Inspecting HTTP management endpoints with read-only GET requests…';
 try{
  const r=await fetch('api/http-diagnostics',{cache:'no-store'});const d=await r.json();
  if(!r.ok){box.textContent=d.error||'HTTP diagnostics failed';return}
  box.innerHTML='<h3>HTTP management discovery</h3><p class="muted">'+escapeHtml(d.note)+'</p><table><thead><tr><th>Path</th><th>Status</th><th>Classification</th><th>Response hash</th></tr></thead><tbody>'+
   d.results.map(p=>'<tr><td>'+escapeHtml(p.path)+'</td><td>'+escapeHtml(String(p.status??'—'))+'</td><td>'+escapeHtml(p.classification)+(p.same_as?' (same as '+escapeHtml(p.same_as)+')':'')+'</td><td><code>'+escapeHtml((p.sha256||'').slice(0,16))+'</code></td></tr>').join('')+
   '</tbody></table><p class="muted">Unauthenticated only. Admin-only functions are not tested until the exact login flow is verified.</p>';
 }catch(e){box.textContent='HTTP diagnostics failed: '+e}
}

function reboot(){if(confirm('Reboot the router now? Internet access will be interrupted.'))action('reboot')}
refresh();setInterval(refresh,15000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "HuaweiHS8545MApp/1.0"

    def log_message(self, fmt: str, *args) -> None:
        LOG.info("HTTP " + fmt, *args)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/health":
            return json_response(self, 200, {"ok": True})
        if path == "/api/status":
            with STATE_LOCK:
                data = {k: v for k, v in STATE.items() if k != "raw"}
            return json_response(self, 200, data)
        if path == "/api/http-diagnostics":
            cfg = get_options()
            host = str(cfg.get("host", "")).strip()
            if not host:
                return json_response(self, 400, {"error": "Set the router host in add-on options first."})
            if not bool(cfg.get("http_enabled", True)):
                return json_response(self, 403, {"error": "HTTP diagnostics are disabled in add-on options."})
            try:
                result = http_readonly_probe(host, int(cfg.get("http_port", 80)))
            except Exception as exc:
                LOG.warning("HTTP diagnostics failed: %s", exc)
                return json_response(self, 502, {"error": "HTTP probe failed: " + type(exc).__name__})
            return json_response(self, 200, result)
        if path == "/api/diagnostics":
            cfg = get_options()
            host = str(cfg.get("host", "")).strip()
            if not host:
                return json_response(self, 400, {"error": "Set the router host in add-on options first."})
            protocols = []
            for port, label in ((23, "Telnet"), (22, "SSH"), (80, "HTTP"), (443, "HTTPS")):
                reachable = False
                detail = "closed or filtered"
                try:
                    with socket.create_connection((host, port), timeout=2):
                        reachable = True
                        detail = "TCP port reachable; protocol/authentication not yet verified"
                except (OSError, TimeoutError):
                    pass
                protocols.append({"name": label, "port": port, "reachable": reachable, "detail": detail})
            with STATE_LOCK:
                raw = dict(STATE.get("raw", {}))
                connected = STATE.get("connected", False)
                updated = STATE.get("last_update")
            sysinfo = raw.get("sys", "")
            command_checks = []
            for key, command in (("sys", "display sysinfo"), ("wan", "display wan layer all"),
                                 ("optic", "display optic"), ("mac", "display macaddress"),
                                 ("dhcp", "display dhcp server user all")):
                output = raw.get(key, "")
                command_checks.append({
                    "command": command,
                    "observed": bool(output.strip()),
                    "excerpt": output.strip()[-900:] if output.strip() else "No output captured yet; wait for a successful poll."
                })
            return json_response(self, 200, {
                "host": host, "protocols": protocols, "connected": connected,
                "last_update": updated, "sysinfo": sysinfo.strip()[-2500:],
                "read_only_commands": command_checks,
                "note": "Port reachability does not prove the service accepts login or supports configuration changes. No write/configuration commands were executed."
            })
        if path in ("/", "/index.html"):
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/action":
            return self.send_error(404)
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 4096)
            payload = json.loads(self.rfile.read(length))
            action_name = payload.get("action")
            if action_name not in COMMANDS:
                return json_response(self, 400, {"error": "Unsupported action"})
            command = COMMANDS[action_name]
            if command is None:
                threading.Thread(target=lambda: asyncio.run(self_refresh()), daemon=True).start()
                return json_response(self, 202, {"message": "Refresh requested"})
            if action_name == "reboot":
                # Reboot is an explicit destructive operation; the UI asks for confirmation.
                pass
            result = asyncio.run(telnet_command(command))
            if action_name == "reboot":
                return json_response(self, 200, {"message": "Reboot command sent. Router may become unreachable temporarily."})
            return json_response(self, 200, {"message": "Command sent", "response": result[-500:]})
        except Exception as exc:
            LOG.exception("Action failed")
            return json_response(self, 502, {"error": str(exc)})


async def self_refresh() -> None:
    try:
        await collect()
    except Exception as exc:
        with STATE_LOCK:
            STATE.update(connected=False, error=str(exc), last_update=datetime.now(timezone.utc).isoformat())


def main() -> None:
    threading.Thread(target=worker, daemon=True).start()
    port = int(os.getenv("PORT", "8097"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    LOG.info("Huawei HS8545M standalone app listening on %s", port)
    try:
        server.serve_forever()
    finally:
        STOP.set()
        server.server_close()


if __name__ == "__main__":
    main()
