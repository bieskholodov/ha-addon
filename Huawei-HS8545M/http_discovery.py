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
    "/",
    "/login.asp",
    "/asp/GetRandCount.asp",
    "/index.asp",
    "/frame.asp",
    "/refresh.asp",
    "/html/ssmp/common/refreshTime.asp",
    "/html/ssmp/wan/waninfo.asp",
    # Exact management-page paths discovered in the router's own frame.asp menu.
    "/html/bbsp/waninfo/waninfo.asp",
    "/html/bbsp/common/wan_list_info.asp",
    "/html/bbsp/common/userinfo.asp",
    "/html/bbsp/common/managemode.asp",
    "/html/amp/wlaninfo/wlaninfo.asp",
    "/html/amp/common/wlan_list.asp",
    "/html/amp/wificoverinfo/wlancoverinfo.asp",
    "/html/voip/status/voipmaintain.asp",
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
    # Never expose standalone 32-character hexadecimal login counters in excerpts.
    text = re.sub(r"(?i)(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", "[REDACTED_TOKEN]", text)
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


_READ_ONLY_ENDPOINT_WORDS = re.compile(
    r"(?:wan|wlan|ssid|dhcp|device|client|user|status|info|list|acquire|refresh|address|ipv6)",
    re.I,
)


def _discover_read_only_routes(base: str, page_path: str, page_text: str) -> list[str]:
    """Extract same-origin ASP references likely to expose status/list data; never execute them."""
    candidates = set()
    patterns = (
        r"""(?i)\b(?:src|href)\s*=\s*["']([^"']+?\.asp(?:\?[^'"\s]*)?)["']""",
        r"""(?i)\b(?:url|action)\s*[:=]\s*["']([^"']+?\.asp(?:\?[^'"\s]*)?)["']""",
    )
    page_url = urllib.parse.urljoin(base + "/", page_path.lstrip("/"))
    base_parts = urllib.parse.urlsplit(base)
    for pattern in patterns:
        for match in re.finditer(pattern, page_text):
            raw = unescape(match.group(1)).replace("&amp;", "&")
            absolute = urllib.parse.urljoin(page_url, raw)
            parts = urllib.parse.urlsplit(absolute)
            if parts.scheme not in ("http", "https") or parts.hostname != base_parts.hostname:
                continue
            path = parts.path
            if not path.lower().endswith(".asp"):
                continue
            if not _READ_ONLY_ENDPOINT_WORDS.search(path.rsplit("/", 1)[-1]):
                continue
            if path != page_path and len(candidates) < 40:
                candidates.add(path)
    return sorted(candidates)


def handle_get(handler, path: str) -> bool:
    if path == "/api/http-discovery/status":
        with _LOCK:
            sessions = [{"host": host, "status": status} for host, (_, status) in _SESSIONS.items()]
        _json(handler, 200, {"sessions": sessions, "note": "Credentials are not stored; router session cookies remain in memory until app restart."})
        return True
    if path != "/api/http-discovery/probe":
        return False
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
            check_lower = check_text.lower()
            waiting = bool(re.search(r"<title>\s*waiting\.\.\.\s*</title>", check_text, re.I)) or (
                "top.location.replace(pageName)" in check_text and len(check_body) < 1200
            )
            # Verify the session against several firmware-specific pages. The navigation
            # shell alone is insufficient: combine the HS8545M menu script, heartbeat,
            # and a protected management page, rejecting login/waiting redirects.
            login_form = ("username" in check_lower and "password" in check_lower and
                          ("login.cgi" in check_lower or "submitform" in check_lower))
            frame_status, frame_type, frame_body, frame_url = _request(
                opener, base + "/frame.asp", headers={"Referer": base + "/index.asp"}
            )
            heartbeat_status, heartbeat_type, heartbeat_body, heartbeat_url = _request(
                opener, base + "/html/ssmp/common/refreshTime.asp",
                headers={"Referer": base + "/index.asp", "X-Requested-With": "XMLHttpRequest"}
            )
            protected_status, protected_type, protected_body, protected_url = _request(
                opener, base + "/html/bbsp/waninfo/waninfo.asp",
                headers={"Referer": base + "/index.asp"}
            )
            frame_text = frame_body.decode("utf-8", errors="replace")
            frame_lower = frame_text.lower()
            protected_text = protected_body.decode("utf-8", errors="replace")
            protected_lower = protected_text.lower()
            frame_waiting = bool(re.search(r"<title>\s*waiting\.\.\.\s*</title>", frame_text, re.I)) or (
                "top.location.replace(pageName)" in frame_text and len(frame_body) < 1200
            )
            protected_waiting = bool(re.search(r"<title>\s*waiting\.\.\.\s*</title>", protected_text, re.I)) or (
                "top.location.replace(pageName)" in protected_text and len(protected_body) < 1200
            )
            index_shell = (
                check_status == 200 and not waiting and not login_form and
                "frame.asp" in check_lower and "sysusertype" in check_lower
            )
            firmware_menu = (
                frame_status == 200 and not frame_waiting and
                "productname" in frame_lower and "hs8545m" in frame_lower and
                "menuarray" in frame_lower and "html/bbsp/waninfo/waninfo.asp" in frame_lower
            )
            heartbeat_ok = heartbeat_status == 200 and heartbeat_body.strip() == b"1"
            protected_page_ok = (
                protected_status == 200 and not protected_waiting and
                len(protected_body) > 2000 and "login.css" not in protected_lower and
                "safelogin.js" not in protected_lower and
                "wan_list_info.asp" in protected_lower
            )
            session_accessible = bool(index_shell and firmware_menu and heartbeat_ok and protected_page_ok)
            # These firmware endpoints may return templates/helper scripts without login.
            # Do not call that authenticated until live data is independently recognized.
            session_state = "session_accessible_data_unverified" if session_accessible else "unconfirmed"
            with _LOCK:
                _SESSIONS[configured_host] = (opener, session_state)
            if session_accessible:
                LOG.info("HTTP diagnostic pages accessible; live router data remains unverified")
                _json(handler, 200, {
                    "ok": True, "authenticated": False, "session_accessible": True,
                    "live_data_confirmed": False, "state": session_state,
                    "message": "HS8545M navigation, heartbeat, and WAN page are accessible, but these may be templates available without authentication. Authentication and live WAN values are NOT confirmed. Run the read-only probes and inspect live-value evidence. Credentials were not saved; only session cookies remain in memory.",
                    "check_http_status": check_status, "check_content_type": check_type,
                    "check_path": urllib.parse.urlparse(check_url).path,
                    "frame_http_status": frame_status,
                    "frame_path": urllib.parse.urlparse(frame_url).path,
                    "heartbeat_http_status": heartbeat_status,
                    "heartbeat_path": urllib.parse.urlparse(heartbeat_url).path,
                    "protected_http_status": protected_status,
                    "protected_path": urllib.parse.urlparse(protected_url).path,
                })
            else:
                LOG.info("HTTP diagnostic login unconfirmed for configured router host; cookies retained in memory")
                _json(handler, 200, {
                    "ok": False, "authenticated": False, "session_accessible": False,
                    "live_data_confirmed": False, "state": session_state,
                    "message": "Login POST completed, but management-page access is not confirmed: a waiting/placeholder page, login form, or missing firmware markers was detected. Run the read-only probes to diagnose the firmware response.",
                    "login_http_status": status, "check_http_status": check_status,
                    "check_content_type": check_type,
                    "check_path": urllib.parse.urlparse(check_url).path,
                    "check_classification": "waiting_placeholder" if waiting else ("login_form" if login_form else "unconfirmed_page"),
                    "frame_http_status": frame_status,
                    "frame_classification": "waiting_placeholder" if frame_waiting else ("hs8545m_menu_detected" if firmware_menu else "menu_not_confirmed"),
                    "heartbeat_http_status": heartbeat_status,
                    "heartbeat_value_is_one": heartbeat_body.strip() == b"1",
                    "protected_http_status": protected_status,
                    "protected_page_validated": protected_page_ok,
                    "check_excerpt": _safe_excerpt(check_body, 500),
                })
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
    protected_login_redirect = False
    live_value_evidence = []
    discovered_routes: dict[str, str] = {}
    for route in PATHS:
        try:
            status, content_type, body, final_url = _request(
                opener, base + route,
                headers={"Referer": base + "/index.asp", "X-Requested-With": "XMLHttpRequest"},
            )
            text = body.decode("utf-8", errors="replace")
            lower = text.lower()
            if route in ("/html/bbsp/waninfo/waninfo.asp", "/html/amp/wlaninfo/wlaninfo.asp"):
                for candidate in _discover_read_only_routes(base, route, text):
                    if candidate not in PATHS and candidate not in discovered_routes:
                        discovered_routes[candidate] = route
            waiting = bool(re.search(r"<title>\s*waiting\.\.\.\s*</title>", text, re.I)) or (
                "top.location.replace(pageName)" in text and len(body) < 1200
            ) or ("please wait" in lower and len(text) < 1000)
            login_form = ("username" in lower and "password" in lower and
                          ("login.cgi" in lower or "submitform" in lower))
            signals = []
            for word in ("logout", "user device information", "dhcp", "mac", "wan", "ssid", "ip address", "refresh"):
                if word in lower:
                    signals.append(word)
            # Classify by page role, not generic words embedded in scripts.
            # A 200 response or menu shell is not evidence of an authenticated session.
            route_path = urllib.parse.urlparse(final_url).path.lower()
            if waiting:
                classification = "waiting_placeholder"
            elif login_form or "login.css" in lower or "safelogin.js" in lower:
                classification = "login_page_or_session_expired"
            elif status >= 400:
                classification = "http_error"
            elif route_path.endswith("/getrandcount.asp") and TOKEN_RE.search(text):
                classification = "login_challenge_counter_not_management_data"
            elif route_path.endswith("/refreshtime.asp") and text.strip() == "1":
                classification = "heartbeat_value_not_authentication"
            elif route_path.endswith("/refresh.asp") and ("checkheart" in lower or "refreshtime.asp" in lower):
                classification = "session_heartbeat_script_not_data"
            elif route_path.endswith("/index.asp") and ("frame.asp" in lower or "sysusertype" in lower or "curusertype" in lower):
                classification = "management_navigation_shell_not_authentication"
            elif route_path.endswith("/frame.asp") and ("<script" in lower or "menu" in lower or "frame" in lower):
                classification = "navigation_frame_script_not_live_data"
            elif "function ipaddressacquireipitem" in lower and "this.ipaddress" in lower:
                classification = "javascript_data_model_no_live_values"
            elif route_path in ("/html/bbsp/common/wan_list_info.asp", "/html/bbsp/common/userinfo.asp", "/html/bbsp/common/managemode.asp", "/html/amp/common/wlan_list.asp") and status < 400:
                classification = "supporting_script_candidate_not_proof_of_live_values"
            elif route_path in ("/html/bbsp/waninfo/waninfo.asp", "/html/amp/wlaninfo/wlaninfo.asp", "/html/amp/wificoverinfo/wlancoverinfo.asp", "/html/voip/status/voipmaintain.asp") and status < 400:
                classification = "firmware_menu_page_candidate_needs_content_validation"
            elif "errcode" in lower and "0xf7200006" in lower:
                classification = "firmware_error_page"
            elif signals:
                classification = "unverified_content_signals_only"
            else:
                classification = "unknown_content"
            if route_path in ("/html/bbsp/waninfo/waninfo.asp", "/html/amp/wlaninfo/wlaninfo.asp") and (
                login_form or "login.css" in lower or "safelogin.js" in lower or waiting
            ):
                protected_login_redirect = True
            # Candidate markers are diagnostic hints only; static templates may contain them.
            if route_path in ("/html/bbsp/waninfo/waninfo.asp", "/html/bbsp/common/wan_list_info.asp",
                              "/html/bbsp/common/wanaddressacquire.asp",
                              "/html/amp/wlaninfo/wlaninfo.asp", "/html/amp/common/wlan_list.asp"):
                if re.search(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])", text):
                    live_value_evidence.append({"path": route, "marker": "ipv4_literal_present_not_proof_of_live_value"})
                if re.search(r"(?i)(?:\bssid\s*=|this\.ssid\s*=|ipaddress\s*=|this\.ipaddress\s*=)", text):
                    live_value_evidence.append({"path": route, "marker": "data_model_fields_present_not_proof_of_live_value"})
            results.append({
                "path": route, "http_status": status, "content_type": content_type,
                "bytes": len(body), "final_path": urllib.parse.urlparse(final_url).path,
                "classification": classification,
                "looks_like_waiting_page": waiting, "looks_like_login_page": login_form,
                "signals": signals, "excerpt": _safe_excerpt(body),
            })
        except Exception as exc:
            results.append({"path": route, "error": type(exc).__name__})
    # Probe only same-origin ASP paths referenced by WAN/WLAN pages and matching
    # read-only status/list naming. Do not submit forms or follow arbitrary action URLs.
    for route, source_page in sorted(discovered_routes.items()):
        try:
            status, content_type, body, final_url = _request(
                opener, base + route,
                headers={"Referer": base + source_page, "X-Requested-With": "XMLHttpRequest"},
            )
            text = body.decode("utf-8", errors="replace")
            lower = text.lower()
            final_path = urllib.parse.urlparse(final_url).path
            waiting = bool(re.search(r"<title>\s*waiting\.\.\.\s*</title>", text, re.I)) or (
                "top.location.replace(pageName)" in text and len(body) < 1200
            )
            login_form = ("username" in lower and "password" in lower and
                          ("login.cgi" in lower or "submitform" in lower))
            if waiting or login_form or "login.css" in lower or "safelogin.js" in lower:
                classification = "login_or_waiting_response"
                protected_login_redirect = True
            elif status >= 400:
                classification = "http_error"
            elif re.search(r"(?i)function\s+st\w+|this\.\w+\s*=", text) and not re.search(
                r"""(?i)\b(?:wanip|ipaddress|defaultgateway|ssid)\s*=\s*["'][^"']+["']""", text
            ):
                classification = "javascript_model_or_template"
            elif content_type and ("json" in content_type.lower() or "xml" in content_type.lower()):
                classification = "structured_response_candidate_needs_value_validation"
            else:
                classification = "discovered_read_only_candidate_needs_manual_validation"
            markers = []
            if re.search(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])", text):
                markers.append("ipv4_literal_present_not_proof_of_live_value")
            if re.search(r"""(?i)(?:wanip|ipaddress|defaultgateway|ssid)\s*=\s*["'][^"']+["']""", text):
                markers.append("nonempty_data_assignment_candidate_not_proof_of_live_value")
            if markers:
                live_value_evidence.append({"path": route, "source_page": source_page, "markers": markers})
            results.append({
                "path": route, "source_page": source_page, "http_status": status,
                "content_type": content_type, "bytes": len(body),
                "final_path": final_path, "classification": classification,
                "looks_like_waiting_page": waiting, "looks_like_login_page": login_form,
                "signals": markers, "excerpt": _safe_excerpt(body),
            })
        except Exception as exc:
            results.append({"path": route, "source_page": source_page, "error": type(exc).__name__})
    if protected_login_redirect:
        current_state = "login_required_or_session_expired"
    elif session[1] == "session_accessible_data_unverified":
        current_state = "session_accessible_data_unverified"
    else:
        current_state = "unconfirmed"
    with _LOCK:
        _SESSIONS[configured_host] = (opener, current_state)
    _json(handler, 200, {
        "results": results,
        "session_state": current_state,
        "authenticated": False,
        "live_data_confirmed": False,
        "session_accessible": current_state == "session_accessible_data_unverified",
        "protected_login_redirect_detected": protected_login_redirect,
        "live_value_candidate_markers": live_value_evidence,
        "discovered_read_only_candidates": [{"path": route, "source_page": source} for route, source in sorted(discovered_routes.items())],
        "all_waiting_placeholders": bool(results) and all(item.get("classification") == "waiting_placeholder" for item in results),
        "note": "GET-only probes. No router configuration or state-changing commands were sent. This diagnostic does not claim authentication or live data based on HTTP 200, menu scripts, heartbeat value, IP literals, or JavaScript field names. Candidate markers require manual/content-specific validation."
    })
    return True
