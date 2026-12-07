"""Temporary, read-only HTTP discovery for Huawei HS8545M firmware."""
from __future__ import annotations

import base64
import http.cookiejar
import json
import logging
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from html import unescape

LOG = logging.getLogger("huawei_hs8545m.http_discovery")
_LOCK = threading.Lock()
_SESSIONS: dict[str, tuple[urllib.request.OpenerDirector, str]] = {}
TOKEN_RE = re.compile(r"(?i)\b([0-9a-f]{32})\b")
SECRET_RE = re.compile(
    r"(?i)(password|passwd|token|cookie|authorization|sessionid|sid)\s*([=:]\s*)"
    r"([^&;\s\"'<>]+)"
)
PATHS = [
    "/index.asp",
    "/refresh.asp",
    "/html/ssmp/common/refreshTime.asp",
    "/html/ssmp/wan/waninfo.asp",
    "/html/ssmp/status/deviceinfo.asp",
    "/html/ssmp/dhcp/dhcpinfo.asp",
    "/html/bbsp/common/wanaddressacquire.asp",
    "/getpage.gch",
    "/DevInfoGet.cgi",
]


def _json(handler, status: int, data: dict) -> None:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _safe_excerpt(body: bytes, limit: int = 1400) -> str:
    text = body.decode("utf-8", errors="replace")
    text = unescape(text)
    text = SECRET_RE.sub(r"\1\2[REDACTED]", text)
    text = re.sub(r"(?i)(x\.HW_Token|x\.X_HW_Token)\s*[:=]\s*[^&;\s\"'<>]+", r"\1=[REDACTED]", text)
    text = re.sub(r"(?i)(<input[^>]+(?:password|token|cookie)[^>]+value=)[\"'][^\"']*[\"']", r"\1\"[REDACTED]\"", text)
    text = re.sub(r"(?i)(<input[^>]+value=)[\"'][^\"']*[\"']([^>]*(?:password|token|cookie))", r"\1\"[REDACTED]\"\2", text)
    return text[:limit]


def _base(host: str) -> str:
    host = host.strip()
    if not host or any(ch in host for ch in "/?#@"):
        raise ValueError("Router host must be a hostname or LAN IP without a URL path.")
    return "http://" + host


def _request(opener, url: str, data: bytes | None = None, headers: dict | None = None):
    request_headers = {
        "User-Agent": "Huawei-HS8545M-Local-Diagnostic/1.0",
        "Accept": "text/html,application/json,text/plain,*/*",
        "Connection": "close",
    }
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=request_headers, method="POST" if data is not None else "GET")
    try:
        with opener.open(req, timeout=4) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read(512 * 1024), response.geturl()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(512 * 1024)
        finally:
            exc.close()
        return exc.code, exc.headers.get("Content-Type", "") if exc.headers else "", body, url


def handle_get(handler, path: str) -> bool:
    if path == "/api/http-discovery/status":
        with _LOCK:
            sessions = [{"host": host, "status": status} for host, (_, status) in _SESSIONS.items()]
        _json(handler, 200, {"sessions": sessions, "note": "Credentials are not stored; router session cookies remain in memory until app restart."})
        return True
    if path != "/api/http-discovery/probe":
        return False
    host = str(__import__("json").loads("{}").get("host", ""))  # deliberately no query-based target selection
    _json(handler, 400, {"error": "Use the login form first, then submit the read-only probe form."})
    return True


def handle_post(handler, path: str, payload: dict) -> bool:
    if path not in ("/api/http-discovery/login", "/api/http-discovery/probe"):
        return False
    cfg = {}
    try:
        from pathlib import Path
        cfg = json.loads(Path("/data/options.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    configured_host = str(cfg.get("host", "")).strip()
    if not configured_host:
        _json(handler, 400, {"error": "Set the router LAN host in add-on options first."})
        return True
    base = _base(configured_host)
    if path.endswith("/login"):
        username = str(payload.get("username", "")).strip()
        password = str(payload.get("password", ""))
        if not username or not password or len(username) > 128 or len(password) > 256:
            _json(handler, 400, {"error": "Enter the router username and password."})
            return True
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        try:
            status, content_type, token_body, _ = _request(opener, base + "/asp/GetRandCount.asp")
            match = TOKEN_RE.search(token_body.decode("ascii", errors="ignore"))
            if status != 200 or not match:
                _json(handler, 502, {"error": "Could not obtain a fresh login counter from /asp/GetRandCount.asp.", "http_status": status, "content_type": content_type})
                return True
            counter = match.group(1)
            language_cookie = "Cookie=body:Language::id=-1"
            form = urllib.parse.urlencode({
                "UserName": username,
                "PassWord": base64.b64encode(password.encode("utf-8")).decode("ascii"),
                "x.X_HW_Token": counter,
            }).encode("ascii")
            status, content_type, login_body, final_url = _request(
                opener, base + "/login.cgi", form,
                {"Content-Type": "application/x-www-form-urlencoded", "Referer": base + "/login.asp",
                 "Origin": base, "Cookie": language_cookie},
            )
            # Verify the resulting session with a page GET; a 200 from login.cgi alone is not proof.
            check_status, check_type, check_body, check_url = _request(
                opener, base + "/index.asp", headers={"Referer": base + "/login.asp"}
            )
            check_text = check_body.decode("utf-8", errors="replace")
            authenticated = check_status == 200 and (
                "Logout" in check_text or "User Device Information" in check_text
                or ("Status" in check_text and "WAN" in check_text and "Waiting..." not in check_text)
            )
            if not authenticated:
                _json(handler, 401, {
                    "error": "Login was not confirmed. The firmware may use a different login mode or reject this account.",
                    "login_http_status": status, "check_http_status": check_status,
                    "check_content_type": check_type, "check_excerpt": _safe_excerpt(check_body, 500),
                })
                return True
            with _LOCK:
                _SESSIONS[configured_host] = (opener, "authenticated")
            LOG.info("HTTP diagnostic login accepted for configured router host (username omitted)")
            _json(handler, 200, {"ok": True, "message": "Router session appears authenticated. Credentials were not saved; only session cookies remain in memory.", "check_http_status": check_status, "check_content_type": check_type})
            return True
        except Exception as exc:
            LOG.warning("HTTP diagnostic login failed (%s)", type(exc).__name__)
            _json(handler, 502, {"error": "HTTP login attempt failed: " + type(exc).__name__ + ". Check router reachability and firmware login flow."})
            return True

    with _LOCK:
        session = _SESSIONS.get(configured_host)
    if not session:
        _json(handler, 401, {"error": "Log in to the router first."})
        return True
    opener, _ = session
    results = []
    for route in PATHS:
        try:
            status, content_type, body, final_url = _request(
                opener, base + route,
                headers={"Referer": base + "/index.asp", "X-Requested-With": "XMLHttpRequest"},
            )
            text = body.decode("utf-8", errors="replace")
            lower = text.lower()
            waiting = "waiting..." in lower or "please wait" in lower and len(text) < 1000
            signals = []
            for word in ("logout", "user device information", "dhcp", "mac", "wan", "ssid", "ip address", "refresh"):
                if word in lower:
                    signals.append(word)
            results.append({
                "path": route, "http_status": status, "content_type": content_type,
                "bytes": len(body), "final_path": urllib.parse.urlparse(final_url).path,
                "looks_like_waiting_page": waiting, "signals": signals,
                "excerpt": _safe_excerpt(body),
            })
        except Exception as exc:
            results.append({"path": route, "error": type(exc).__name__})
    _json(handler, 200, {
        "results": results,
        "note": "GET-only probes. No router configuration or state-changing commands were sent. A 200 response alone does not prove an endpoint is useful."
    })
    return True
