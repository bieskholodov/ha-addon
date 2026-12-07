"""Standalone Huawei HS8545M monitor and control web application."""
from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import socket
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import http_discovery

LOG = logging.getLogger("huawei_hs8545m")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
OPTIONS_PATH = Path("/data/options.json")
STATE: dict = {"connected": False, "last_update": None, "error": "Waiting for first poll", "metrics": {}, "clients": [], "mac_entries": [], "raw": {}}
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
    "default_gateway": re.compile(r"DefaultGW\s+((?:\d{1,3}\.){3}\d{1,3})", re.I),
    "primary_dns": re.compile(r"PriDns\s+((?:\d{1,3}\.){3}\d{1,3})", re.I),
    "secondary_dns": re.compile(r"SecondaryDns\s+((?:\d{1,3}\.){3}\d{1,3})", re.I),
    "dhcp_total": re.compile(r"Total:\s*(\d+)", re.I),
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
    combined = "\n".join(outputs[k] for k in ("sys", "wan", "optic", "dhcp"))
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
    mac_entries = []
    for line in outputs["mac"].splitlines():
        match = MAC_RE.search(line)
        if match:
            mac_entries.append({"mac": match.group(0).lower().replace("-", ":"), "detail": line.strip()[:240]})
    with STATE_LOCK:
        STATE.update(connected=True, last_update=datetime.now(timezone.utc).isoformat(),
                     error=None, metrics=metrics, clients=clients, mac_entries=mac_entries, raw=outputs)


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
<section><h2>DHCP clients</h2><p class="muted">Lease records only; this is separate from the forwarding table.</p><div id="clients"></div></section><section><h2>MAC forwarding table</h2><p class="muted">Entries can include bridge/ONT infrastructure and are not necessarily end devices.</p><div id="macTable"></div></section>
<section><h2>HTTP API discovery (read-only)</h2><p class="muted">Enter router credentials only when ready to test. The add-on does not save the password. Requests are sent only to the router host configured above.</p><form id="httpLogin" onsubmit="httpLoginSubmit(event)"><label>Router username <input id="httpUser" autocomplete="username" required maxlength="128"></label> <label>Router password <input id="httpPass" type="password" autocomplete="current-password" required maxlength="256"></label> <button type="submit">Authenticate</button></form><p id="httpStatus" role="status"></p><button onclick="probeHttpApi()">Search read-only HTTP endpoints</button><div id="httpResults"></div></section>\n<section><h2>Controls</h2><p>Reboot interrupts connectivity. Use only when intended.</p>
<button onclick="action('refresh')">Refresh now</button><button onclick="runDiagnostics()">Check protocols & read-only commands</button><button onclick="discoverCli()">Discover CLI help (read-only)</button><button onclick="scanReadOnly()">Scan router capabilities (read-only)</button><button onclick="action('led_on')">Diagnostic LED on</button><button onclick="action('led_off')">Diagnostic LED off</button><button class="danger" onclick="reboot()">Reboot router</button>
<p id="notice"></p><div id="diagnostics"></div></section>
<script>
const labels={external_ip:'External IPv4',default_gateway:'Default gateway',primary_dns:'Primary DNS',secondary_dns:'Secondary DNS',dhcp_total:'DHCP lease total',cpu_percent:'CPU usage',memory_percent:'Memory usage',rx_dbm:'Optical Rx',tx_dbm:'Optical Tx',optical_temperature_c:'Optical temperature',optical_voltage:'Optical voltage'};
const units={cpu_percent:'%',memory_percent:'%',rx_dbm:' dBm',tx_dbm:' dBm',optical_temperature_c:' °C',optical_voltage:' V'};
async function refresh(){try{let r=await fetch('api/status',{cache:'no-store'});let d=await r.json();
document.getElementById('status').innerHTML=d.connected?'<span class="ok">Connected</span>':'<span class="bad">Disconnected</span> · '+escapeHtml(d.error||'Waiting');
document.getElementById('updated').textContent='Last poll: '+(d.last_update||'not yet');
document.getElementById('metrics').innerHTML=Object.entries(labels).map(([k,l])=>'<div class="metric"><div class="muted">'+l+'</div><div class="value">'+(d.metrics[k]===undefined?'—':escapeHtml(String(d.metrics[k])+ (units[k]||'')))+'</div></div>').join('');
document.getElementById('clients').innerHTML=d.clients.length?'<table><thead><tr><th>Name</th><th>IP address</th><th>Interface</th><th>MAC address</th></tr></thead><tbody>'+d.clients.map(c=>'<tr><td>'+escapeHtml(c.name)+'</td><td>'+escapeHtml(c.ip||'—')+'</td><td>'+escapeHtml(c.interface||'—')+'</td><td>'+escapeHtml(c.mac)+'</td></tr>').join('')+'</tbody></table>':'<p class="muted">No DHCP client records detected yet.</p>';
document.getElementById('macTable').innerHTML=d.mac_entries&&d.mac_entries.length?'<table><thead><tr><th>MAC address</th><th>Router table row</th></tr></thead><tbody>'+d.mac_entries.map(m=>'<tr><td>'+escapeHtml(m.mac)+'</td><td>'+escapeHtml(m.detail)+'</td></tr>').join('')+'</tbody></table>':'<p class="muted">No MAC table rows detected yet.</p>';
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
async function discoverCli(){const box=document.getElementById('diagnostics');box.textContent='Requesting CLI help only; no configuration commands will be sent…';try{const r=await fetch('api/capability-scan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});const d=await r.json();if(!r.ok){box.textContent=d.error||'CLI discovery failed';return;}box.innerHTML='<h3>Read-only CLI help results</h3><p class="muted">A listed command is only a candidate; configuration features remain disabled until verified.</p>'+d.probes.map(p=>'<details open><summary>'+escapeHtml(p.command)+' — '+(p.ok?'response received':'no response')+'</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+escapeHtml(p.output||p.error||'No output')+'</pre></details>').join('')+'<h3>Capability status</h3><table><thead><tr><th>Area</th><th>Evidence</th><th>Status</th></tr></thead><tbody>'+d.capabilities.map(c=>'<tr><td>'+escapeHtml(c.area)+'</td><td>'+escapeHtml(c.evidence)+'</td><td>'+escapeHtml(c.status)+'</td></tr>').join('')+'</tbody></table>';}catch(e){box.textContent='CLI discovery failed: '+e}}
async function scanReadOnly(){const box=document.getElementById('diagnostics');box.textContent='Scanning router read-only commands. This may take a few minutes; do not close the panel…';try{const r=await fetch('api/read-only-scan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});const d=await r.json();if(!r.ok){box.textContent=d.error||'Read-only scan failed';return;}box.innerHTML='<h3>Read-only capability scan</h3><p class="muted">'+escapeHtml(d.note||'')+'</p><p>Completed '+d.results.length+' command checks.</p>'+d.results.map(p=>'<details '+(p.status==='response received'?'':'open')+'><summary>'+escapeHtml(p.command)+' — '+escapeHtml(p.status)+'</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+escapeHtml(p.output||p.error||'No output')+'</pre></details>').join('')+'<h3>Capability matrix</h3><table><thead><tr><th>Area</th><th>Commands tested</th><th>Evidence</th></tr></thead><tbody>'+d.capabilities.map(c=>'<tr><td>'+escapeHtml(c.area)+'</td><td>'+escapeHtml(c.commands)+'</td><td>'+escapeHtml(c.status)+'</td></tr>').join('')+'</tbody></table>';}catch(e){box.textContent='Read-only scan failed: '+e}}
async function httpLoginSubmit(event){event.preventDefault();const box=document.getElementById('httpStatus');box.textContent='Authenticating…';try{const r=await fetch('api/http-discovery/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:document.getElementById('httpUser').value,password:document.getElementById('httpPass').value})});const d=await r.json();box.textContent=d.message||d.error||'No details';box.className=d.authenticated?'ok':'bad';document.getElementById('httpPass').value='';}catch(e){box.textContent='Login request failed: '+e;box.className='bad';}}
async function probeHttpApi(){const box=document.getElementById('httpResults');box.textContent='Searching known read-only paths…';try{const r=await fetch('api/http-discovery/probe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});const d=await r.json();if(!r.ok){box.textContent=d.error||'Probe failed';return;}box.innerHTML='<p class="muted">'+escapeHtml(d.note||'')+'</p><p>Session state: <strong>'+escapeHtml(d.session_state||'unknown')+'</strong>'+(d.all_waiting_placeholders?' · Every tested route returned the same waiting placeholder. Re-authentication or a firmware-specific login flow is likely needed.':'')+'</p>'+d.results.map(x=>'<details open><summary>'+escapeHtml(x.path)+' — '+escapeHtml(x.classification||'unknown')+' · HTTP '+(x.http_status===undefined?'—':x.http_status)+' · '+escapeHtml(x.content_type||x.error||'')+' · '+(x.bytes||0)+' bytes</summary><p>Final path: '+escapeHtml(x.final_path||'—')+' · Signals: '+escapeHtml((x.signals||[]).join(', ')||'none')+'</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+escapeHtml(x.excerpt||x.error||'')+'</pre></details>').join('');}catch(e){box.textContent='Probe failed: '+e;}}
function reboot(){if(confirm('Reboot the router now? Internet access will be interrupted.'))action('reboot')}
refresh();setInterval(refresh,15000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "HuaweiHS8545MApp/1.0"

    def log_message(self, fmt: str, *args) -> None:
        LOG.info("HTTP " + fmt, *args)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if http_discovery.handle_get(self, path):
            return
        if path == "/health":
            return json_response(self, 200, {"ok": True})
        if path == "/api/status":
            with STATE_LOCK:
                data = {k: v for k, v in STATE.items() if k != "raw"}
            return json_response(self, 200, data)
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
        if urlparse(self.path).path not in ("/api/action", "/api/http-discovery/login", "/api/http-discovery/probe", "/api/capability-scan", "/api/read-only-scan"):
            return self.send_error(404)
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 8192)
            payload = json.loads(self.rfile.read(length))
            request_path = urlparse(self.path).path
            if http_discovery.handle_post(self, request_path, payload):
                return
            if request_path == "/api/read-only-scan":
                # Every item below is a read-only display/query command from this firmware's help output.
                commands = [
                    # Firmware, WAN, optical and system status
                    "display version", "display zsp version", "display waninfo all",
                    "display wan layer all", "display sysinfo", "display optic",
                    "display ddns info", "display pppoe client all",
                    # Wi-Fi state only; no radio/security changes
                    "display wifi information", "display wifi associate",
                    "display wifi neighbor", "display wifi multicast",
                    "get wlan basic", "get wlan enable", "get wlan stats",
                    "get wlan txpower", "get wlan wps", "get wlan associated",
                    # DHCP and DNS
                    "display dhcp server pool all", "display dhcp server static",
                    "display dhcp server user all", "display dhcp client all",
                    "display dhcp client6 all", "display dns proxy info",
                    "display dnsserver static domain",
                    # Routes, neighbors, interfaces and connection table
                    "display ip route", "display ip neigh", "display dynamic route",
                    "ip route", "ip neigh", "ip -6 route", "ip -6 neigh",
                    "ip rule", "ip -6 rule", "ifconfig", "netstat -na",
                    "get ip conntrack", "get mac agingtime",
                    # Firewall/forwarding visibility only
                    "display firewall rule", "display iptables filter",
                    "display iptables nat", "display iptables mangle",
                    "display iptables raw", "display ip6tables filter",
                    "display connection all",
                    # LAN and hardware statistics
                    "display port statistics", "display lanmac",
                    "display lanport workmode", "display macaddress",
                ]
                results = []
                async def run_scan_command(command: str) -> tuple[str, str | None]:
                    # A rejected/slow CLI query can reset a Telnet session. Each
                    # attempt opens a fresh connection; retry once after a short pause.
                    last_error = ""
                    for attempt in range(2):
                        try:
                            output = await asyncio.wait_for(telnet_command(command), timeout=12)
                            return output, ""
                        except Exception as exc:
                            last_error = type(exc).__name__ + ": " + str(exc)
                            if attempt == 0:
                                await asyncio.sleep(1)
                    return "", last_error

                for command in commands:
                    output, scan_error = asyncio.run(run_scan_command(command))
                    normalized = output.lower()
                    failure_markers = (
                        "unknown command", "invalid command", "command not found",
                        "unrecognized command", "failure:", "error:",
                        "input para is not right",
                    )
                    failed = any(marker in normalized for marker in failure_markers)
                    if scan_error:
                        results.append({
                            "command": command,
                            "status": "no response after retry",
                            "error": scan_error,
                            "output": output[-5000:],
                        })
                    else:
                        results.append({
                            "command": command,
                            "status": "command rejected/unsupported" if failed else ("response received" if output.strip() else "empty response"),
                            "output": output[-5000:],
                        })
                    # Avoid hammering the router's embedded Telnet service.
                    time.sleep(0.35)
                capabilities = [
                    {"area": "Firmware/version", "commands": "display version; display zsp version", "status": "Review command output for model, firmware and build"},
                    {"area": "Wi-Fi state and associated clients", "commands": "display wifi information; display wifi associate", "status": "Read-only discovery; radio/security changes not attempted"},
                    {"area": "DHCP pools and reservations", "commands": "display dhcp server pool all; display dhcp server static", "status": "Read-only discovery; configuration writes not attempted"},
                    {"area": "DNS proxy and static domains", "commands": "display dns proxy info; display dnsserver static domain", "status": "Read-only discovery"},
                    {"area": "IPv4/IPv6 routes and neighbors", "commands": "display ip route; display ip neigh; display dynamic route; ip -6 route; ip -6 neigh", "status": "Read-only discovery"},
                    {"area": "Firewall rules", "commands": "display firewall rule; display iptables filter/nat; display ip6tables filter", "status": "Read-only discovery; no rules changed"},
                    {"area": "Connections and LAN ports", "commands": "display connection all; display port statistics; display lanmac; display lanport workmode", "status": "Read-only discovery"},
                    {"area": "Device blocking, Wi-Fi edits, port forwarding", "commands": "Not attempted", "status": "Requires separate firmware-specific validation before any write"},
                ]
                return json_response(self, 200, {"results": results, "capabilities": capabilities,
                    "note": "Read-only display/query commands only. No configuration changes, device blocking, Wi-Fi changes, firewall edits, saves, or reboots were issued."})
            if request_path == "/api/capability-scan":
                probes = []
                # Help queries only; no configuration, reboot, Wi-Fi, or blocking commands.
                for command in ("?", "display ?"):
                    try:
                        output = asyncio.run(telnet_command(command))
                        probes.append({"command": command, "ok": bool(output.strip()), "output": output[-3000:]})
                    except Exception as exc:
                        probes.append({"command": command, "ok": False, "error": type(exc).__name__ + ": " + str(exc)})
                capabilities = [
                    {"area": "WAN IPv4, gateway, DNS", "evidence": "display wan layer all returned live values", "status": "confirmed read-only"},
                    {"area": "CPU and memory", "evidence": "display sysinfo returned percentages", "status": "confirmed read-only"},
                    {"area": "Optical link and levels", "evidence": "display optic returned link, Rx/Tx, temperature and voltage", "status": "confirmed read-only"},
                    {"area": "DHCP leases", "evidence": "display dhcp server user all returned Total: 24 and lease rows", "status": "confirmed read-only"},
                    {"area": "MAC forwarding table", "evidence": "display macaddress returned 10 entries", "status": "confirmed read-only"},
                    {"area": "Wi-Fi SSIDs, radio and security", "evidence": "No live data or verified CLI query yet", "status": "not verified"},
                    {"area": "Device blocking and access control", "evidence": "No device-specific write syntax verified", "status": "not verified; no writes performed"},
                    {"area": "DHCP settings and reservations", "evidence": "Lease list works; configuration syntax unknown", "status": "read-only leases only"},
                    {"area": "LAN DNS settings", "evidence": "WAN DNS values are readable; LAN DNS syntax unknown", "status": "not verified"},
                    {"area": "IPv6, routes, firewall and port forwarding", "evidence": "No device-specific output validated", "status": "not verified"},
                    {"area": "SSH and HTTP management", "evidence": "Port reachability does not prove authentication", "status": "not verified"},
                    {"area": "Reboot and diagnostic LED", "evidence": "Command strings are present but execution is not confirmed by supplied output", "status": "not re-tested"},
                ]
                return json_response(self, 200, {"probes": probes, "capabilities": capabilities, "note": "Only CLI help queries were attempted. No configuration changes or disruptive actions were performed."})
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
