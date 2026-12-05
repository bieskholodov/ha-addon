#!/usr/bin/env python3
"""Local M3U editor; applies edits to source and refreshes IDC output."""
from __future__ import annotations

import hashlib
import base64
import json
import logging
import os
import re
import shutil
import uuid
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import http.cookiejar
import ipaddress
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, urljoin

LOG = logging.getLogger("idc_iptv_editor")
DATA_DIR = Path("/data")
OPTIONS_FILE = DATA_DIR / "options.json"
CREDENTIALS_FILE = DATA_DIR / "idc_credentials.json"
EDITS_FILE = DATA_DIR / "channel_edits.json"
NAMES_FILE = DATA_DIR / "channel_names.json"
CATALOG_FILE = DATA_DIR / "idc_channel_catalog.json"
CUSTOM_LOGOS_FILE = DATA_DIR / "custom_channel_logos.json"
HA_CONFIG_DIR = Path(os.environ.get("HA_CONFIG_DIR", "/homeassistant"))
WWW_DIR = Path(os.environ.get("WWW_DIR", str(HA_CONFIG_DIR / "www"))).resolve()
CUSTOM_LOGOS_DIR = WWW_DIR / "idc_logos"
STANDALONE = os.environ.get("IDC_STANDALONE", "0").lower() in ("1", "true", "yes")
HTTP_USER = os.environ.get("HTTP_USER", "")
HTTP_PASSWORD = os.environ.get("HTTP_PASSWORD", "")
PORT = int(os.environ.get("PORT", "8098"))
SESSION = {"ss": None, "domain": "iptv-live.idc.md", "status": "Ожидание авторизации", "last_ok": None}
SESSION_LOCK = threading.RLock()
SCAN_LOCK = threading.RLock()
SCAN_STOP = threading.Event()
CREDENTIALS_CHANGED = threading.Event()
SCAN_STATE = {"running": False, "start": 0, "end": 0, "current": 0, "checked": 0, "found": [], "error": None, "started_at": None, "finished_at": None}
DEAD_LOCK = threading.RLock()
DEAD_STOP = threading.Event()
DEAD_STATE = {"running": False, "total": 0, "checked": 0, "skipped": 0, "deleted": 0, "results": [], "error": None, "started_at": None, "finished_at": None}
DEAD_SETTINGS_FILE = DATA_DIR / "dead_scan_settings.json"
DEAD_HISTORY_FILE = DATA_DIR / "dead_scan_history.json"
DEAD_SCHEDULER_CHANGED = threading.Event()
SESSION_OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
SESSION_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
    "Referer": "https://idc.md",
    "Origin": "https://idc.md",
}

INDEX_HTML = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IDC IPTV Editor</title>
<style>
:root{color-scheme:dark;--bg:#111827;--panel:#1f2937;--line:#374151;--text:#f3f4f6;--muted:#9ca3af;--accent:#60a5fa}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px system-ui, sans-serif}
header{padding:20px 24px;background:linear-gradient(135deg,#0b1220 0%,#14243a 100%);border-bottom:1px solid var(--line)}.head-inner{max-width:1500px;margin:auto}h1{font-size:23px;letter-spacing:.2px;margin:0 0 5px}.head-sub{color:var(--muted);font-size:13px;margin-bottom:16px}.session-card{border:1px solid #33465f;background:rgba(15,23,42,.72);border-radius:13px;padding:13px 15px}.session-top{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}.session-title{font-weight:650;font-size:14px}.session-pill{display:inline-flex;align-items:center;gap:7px;padding:5px 10px;border-radius:999px;background:#123b31;color:#86efc1;border:1px solid #21634f;font-size:12px;font-weight:650}.session-dot{width:7px;height:7px;border-radius:50%;background:#34d399;box-shadow:0 0 9px #34d399}.session-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px}.session-item{min-width:0;padding:9px 10px;border:1px solid rgba(71,85,105,.55);border-radius:9px;background:rgba(30,41,59,.55)}.session-label{display:block;color:#94a3b8;font-size:11px;text-transform:uppercase;letter-spacing:.55px;margin-bottom:4px}.session-value{display:block;color:#e2e8f0;font-size:13px;font-weight:550;overflow-wrap:anywhere}.session-paths{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-top:9px}.muted{color:var(--muted);font-size:13px}@media(max-width:850px){.session-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:560px){header{padding:16px 12px}.session-grid,.session-paths{grid-template-columns:1fr}.session-card{padding:11px}}
main{padding:20px;max-width:1500px;margin:auto}.toolbar{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px;align-items:center}
input,button{font:inherit;border-radius:8px;border:1px solid var(--line);padding:9px 11px;background:#111827;color:var(--text)}
input{min-width:120px;width:100%}.sort-toggle{display:inline-flex;align-items:center;gap:7px;padding:8px 11px;border:1px solid var(--line);border-radius:8px;background:#172033;color:#dbeafe;white-space:nowrap}.sort-toggle input{width:16px;min-width:16px;height:16px;margin:0;accent-color:#60a5fa}button{cursor:pointer;background:#263449}button.primary{background:#2563eb;border-color:#2563eb}
#search{max-width:360px}#status{margin:8px 0 14px;color:var(--muted)}
.tablewrap{overflow:auto;border:1px solid var(--line);border-radius:10px}table{border-collapse:collapse;width:100%;min-width:1354px;table-layout:fixed;background:var(--panel)}th,td{padding:9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle;overflow:hidden}th{position:sticky;top:0;background:#172033;z-index:1;font-size:12px;color:#cbd5e1}th:nth-child(1),td:nth-child(1){width:44px}th:nth-child(2),td:nth-child(2){width:190px}th:nth-child(3),td:nth-child(3){width:210px}th:nth-child(4),td:nth-child(4){width:220px}th:nth-child(5),td:nth-child(5){width:150px}th:nth-child(6),td:nth-child(6){width:300px}th:nth-child(7),td:nth-child(7){width:70px}th:nth-child(8),td:nth-child(8){width:70px}th:nth-child(9),td:nth-child(9){width:100px}td.num{color:var(--muted)}td.logo{box-sizing:border-box;padding:9px}td.logo img{width:64px;height:64px;object-fit:contain}td input{display:block;width:100%;min-width:0;max-width:100%;box-sizing:border-box}td input.title,td input.group,td input.logo-url{min-width:0;width:100%}.actions{white-space:nowrap}.actions button{padding:5px 8px;margin:1px}.hiddenrow{opacity:.55}.check{text-align:center}.check input{width:auto;min-width:auto}
@media(max-width:650px){main{padding:10px}header{padding:16px}}

/* IDC IPTV Studio theme */
:root{--bg:#0b1016;--panel:#141d27;--line:#263744;--text:#edf7f8;--muted:#8ea5ae;--accent:#25d6c4}
body{background:radial-gradient(ellipse at 12% 0%,rgba(18,105,112,.18),transparent 34%),#0b1016;color:var(--text);font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
header{padding:24px;background:linear-gradient(120deg,#101923 0%,#142b35 58%,#172332 100%);border-bottom:1px solid #28424b;box-shadow:0 16px 48px rgba(0,0,0,.24)}
.head-inner{max-width:1600px}
.brand-row{display:flex;align-items:center;gap:16px;margin-bottom:20px}
.brand-logo{width:68px;height:68px;object-fit:contain;padding:7px;border-radius:18px;background:linear-gradient(145deg,#fff,#dce9e9);box-shadow:0 8px 28px rgba(0,0,0,.25)}
.brand-copy h1{font-size:25px;letter-spacing:.5px;margin:0 0 4px;font-weight:800}
.brand-copy h1 span{color:#32d6c6}
.head-sub{margin:0;color:#9db5bd;font-size:13px}
.session-card{border:1px solid #2d4952;background:linear-gradient(135deg,rgba(15,31,39,.96),rgba(18,27,39,.94));border-radius:18px;padding:16px 18px;box-shadow:0 12px 32px rgba(0,0,0,.16)}
.session-top{margin-bottom:14px}
.session-title{font-size:14px;letter-spacing:.2px}
.session-grid{gap:11px}
.session-item{padding:12px 13px;border:1px solid rgba(64,100,110,.42);border-radius:12px;background:rgba(22,40,49,.72)}
.session-label{letter-spacing:.7px;font-weight:700;font-size:10px;color:#82a3ad}
.session-value{font-size:13px;color:#e5f4f5}
.session-grid .session-item:before{display:inline-block;margin-right:7px;font-size:13px}
.session-grid .session-item:nth-child(1) .session-label:before{content:"◉  "}
.session-grid .session-item:nth-child(2) .session-label:before{content:"◆  "}
.session-grid .session-item:nth-child(3) .session-label:before{content:"◷  "}
.session-grid .session-item:nth-child(4) .session-label:before{content:"▦  "}
.session-paths .session-item{background:rgba(12,25,33,.7)}
main{max-width:1600px;padding:24px}
.toolbar{gap:9px}
input,button{border-radius:10px;border-color:#30424e;background:#111c25;color:#e8f5f6;transition:border-color .16s,background .16s,transform .16s}
input:focus{outline:none;border-color:#24cbbb;box-shadow:0 0 0 3px rgba(36,203,187,.12)}
.sort-toggle{border-color:#304b55;background:#14232c;color:#cde5e7;border-radius:10px}
.sort-toggle input{accent-color:#22cdbb}
button{background:#1a303a;border-color:#31515a;font-weight:650}
button:hover{background:#23434b;border-color:#35bdb2;transform:translateY(-1px)}
button.primary{background:linear-gradient(135deg,#10a99e,#167e91);border-color:#24cbbb;color:white;box-shadow:0 5px 18px rgba(17,169,158,.2)}
#reload:before{content:"↻";margin-right:7px;font-size:16px}
#add:before{content:"＋";margin-right:7px}
#save:before{content:"✓";margin-right:7px}
#scanStartBtn:before{content:"▶";margin-right:7px}
#scanStopBtn:before{content:"■";margin-right:7px}
#scanNamesSaveBtn:before{content:"▣";margin-right:7px}
#scanAddBtn:before{content:"＋";margin-right:7px}
#search{max-width:390px;background:#101b24}
#status{padding:11px 14px;border:1px solid #263e49;border-radius:11px;background:#111d26;color:#a9c4ca}
.tablewrap{border:1px solid #29414b;border-radius:14px;box-shadow:0 12px 32px rgba(0,0,0,.14)}
table{background:#121c25}
th{background:#1b2b35;color:#b8d2d7;border-bottom:1px solid #36515b}
td{border-bottom-color:#263944}
tbody tr:hover{background:rgba(30,95,99,.12)}
td.logo img{width:104px;height:72px;object-fit:contain;padding:3px;border-radius:8px;background:#eaf0f1}
main>section{border-color:#2b4650!important;background:linear-gradient(145deg,#14232d,#111a24)!important;border-radius:16px!important;box-shadow:0 12px 32px rgba(0,0,0,.15)}
main>section h2{display:flex;align-items:center;gap:10px;color:#e6f6f6}
main>section h2:before{content:"◉";display:grid;place-items:center;width:30px;height:30px;border-radius:9px;background:#123f42;color:#39d8c9;font-size:15px}
#scanProgress{background:linear-gradient(90deg,#17b7a8,#55e2cf)!important}
.muted{color:#91a8b0}
@media(max-width:650px){header{padding:16px 12px}.brand-logo{width:54px;height:54px;border-radius:14px}.brand-copy h1{font-size:20px}.brand-row{gap:12px;margin-bottom:15px}main{padding:12px}}
.logo-tools{display:flex;flex-direction:column;align-items:stretch;gap:7px;margin-top:7px;width:100%;min-width:0;box-sizing:border-box}.logo-tools .logo-url{display:block;width:100%;min-width:0;max-width:none;box-sizing:border-box;font-size:12px;padding:8px 9px}.logo-upload{display:flex;width:100%;min-height:34px;box-sizing:border-box;align-items:center;justify-content:center;gap:6px;padding:7px 9px;border:1px solid #31515a;border-radius:8px;background:#1a303a;color:#d9f4f3;font-size:12px;cursor:pointer}.logo-upload input{display:none}.logo-delete{display:block;width:100%;box-sizing:border-box;font-size:12px;padding:7px 9px;background:#40252b;border-color:#74404a}.logo-empty{display:grid;width:64px;height:64px;box-sizing:border-box;place-items:center;color:#9bb0b8;background:#111d26;border:1px dashed #49616b;border-radius:0;font-size:11px}td.logo{width:190px;min-width:190px;max-width:190px;box-sizing:border-box;padding:9px}td.logo img{display:block;width:64px;height:64px;box-sizing:border-box;object-fit:contain;padding:0;border:0;border-radius:0;background:transparent;box-shadow:none}td.logo .logo-tools{width:160px;max-width:100%}

/* Адаптивная таблица редактора: колонки делят доступную ширину */
.tablewrap{width:100%;max-width:100%;overflow-x:auto}
#rows-table, .tablewrap>table{width:100%;min-width:100%;table-layout:fixed}
.tablewrap>table:not([style*="min-width:600px"]){min-width:100%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(1),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(1){width:4%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(2),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(2){width:15%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(3),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(3){width:13%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(4),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(4){width:14%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(5),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(5){width:9%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(6),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(6){width:19%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(7),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(7){width:7%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(8),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(8){width:7%}
.tablewrap>table:not([style*="min-width:600px"]) th:nth-child(9),
.tablewrap>table:not([style*="min-width:600px"]) td:nth-child(9){width:12%}
.tablewrap>table:not([style*="min-width:600px"]) th,
.tablewrap>table:not([style*="min-width:600px"]) td{padding:7px 6px}
.tablewrap>table:not([style*="min-width:600px"]) td.logo{min-width:0;max-width:none;padding:7px}
.tablewrap>table:not([style*="min-width:600px"]) td.logo .logo-tools{width:100%;max-width:100%}
.tablewrap>table:not([style*="min-width:600px"]) td input{font-size:12px;padding:8px 7px}
.tablewrap>table:not([style*="min-width:600px"]) td.actions button{padding:5px 6px}
@media(max-width:850px){
 .tablewrap>table:not([style*="min-width:600px"]){min-width:980px}
}

/* Первая колонка автоматически подстраивается под кнопку и номер с флажком */
#channelTableWrap>table{table-layout:auto!important}
#channelTableWrap th:first-child,#channelTableWrap td:first-child{width:auto!important;min-width:max-content;white-space:nowrap}
#channelTableWrap th:first-child{padding:7px 9px}
#groupSelectedBtn{display:inline-block;padding:9px 11px!important;font-size:14px!important;min-width:max-content;white-space:nowrap}
/* Таблица каналов: не прижимать элементы управления к правому краю */
#channelTableWrap{display:block;width:100%;max-width:100%;min-width:0;overflow-x:auto;overflow-y:hidden;box-sizing:border-box;padding-right:8px}
#channelTableWrap[hidden]{display:none!important}
#channelTableWrap>table{min-width:1100px;width:100%;table-layout:auto}
#channelTableWrap th:nth-child(9),#channelTableWrap td.actions{min-width:190px;white-space:nowrap;padding-right:14px!important}
#channelTableWrap td.actions{display:table-cell}
#channelTableWrap td.actions button{margin-right:4px}




/* Чекбоксы удаления выделены красным */
td.check input[type="checkbox"][data-key="deleted"]{
  appearance:none;-webkit-appearance:none;
  width:17px;height:17px;min-width:17px;margin:0;
  vertical-align:middle;cursor:pointer;
  border:2px solid #ef5350;border-radius:4px;
  background:#171d25;accent-color:#ef5350;
}
td.check input[type="checkbox"][data-key="deleted"]:checked{
  background-color:#c62828;border-color:#ff6b6b;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='m3 8 3 3 7-7' fill='none' stroke='white' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
  background-repeat:no-repeat;background-position:center;background-size:13px 13px;
}
td.check input[type="checkbox"][data-key="deleted"]:focus-visible{
  outline:2px solid rgba(239,83,80,.45);outline-offset:2px;
}


/* Поле ссылки и кнопки логотипа строго по ширине самого изображения */
td.logo .logo-tools{width:64px!important;min-width:64px;max-width:64px}
td.logo .logo-tools .logo-url,
td.logo .logo-tools .logo-upload,
td.logo .logo-tools .logo-delete{display:block;width:64px!important;min-width:64px;max-width:64px;box-sizing:border-box}


/* Компактная подпись на кнопке загрузки логотипа */
td.logo .logo-tools .logo-upload{
  font-size:10px!important;
  line-height:1.2;
  text-align:center;
  justify-content:center;
  align-items:center;
  padding:6px 2px!important;
  white-space:nowrap;
}


/* Переключатель языка */
.language-switch{display:flex;gap:5px;margin-left:auto;align-items:center}
.language-switch button{min-width:42px;padding:7px 10px;font-size:12px;border-radius:8px}
.language-switch button.active{background:linear-gradient(135deg,#10a99e,#167e91);border-color:#24cbbb;color:#fff}
.brand-row{flex-wrap:wrap}
@media(max-width:560px){.language-switch{margin-left:0}}

/* Встроенный просмотр каналов */
.preview-panel{margin:0 0 16px;padding:14px;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.preview-layout{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(220px,1fr);gap:14px;align-items:start}
.preview-video-wrap{position:relative;background:#05070a;border-radius:8px;overflow:hidden;aspect-ratio:16/9;display:flex;align-items:center;justify-content:center}
#previewVideo{display:block;width:100%;height:100%;max-height:58vh;background:#05070a;object-fit:contain}
.preview-placeholder{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#aab4c2;text-align:center;padding:18px;pointer-events:none}.preview-nav-overlay{position:absolute;z-index:3;top:10px;left:10px;right:10px;display:flex;justify-content:space-between;gap:8px;pointer-events:none}.preview-nav-overlay button{pointer-events:auto;background:rgba(15,20,28,.88);border:1px solid rgba(255,255,255,.35);color:#fff;padding:8px 12px;font-size:13px;box-shadow:0 2px 8px rgba(0,0,0,.35)}.preview-info{min-width:0}.preview-title{font-size:18px;font-weight:700;margin:0 0 8px;overflow-wrap:anywhere}
.preview-url{font-size:12px;color:var(--muted);overflow-wrap:anywhere;max-height:72px;overflow:auto}.preview-controls{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
.preview-controls button{min-width:76px}.preview-error{color:#ff9b9b;font-size:13px;min-height:36px}.preview-btn{white-space:nowrap}.actions .preview-btn{font-size:12px;padding:5px 7px}
@media(max-width:720px){.preview-layout{grid-template-columns:1fr}#previewVideo{max-height:42vh}}
</style></head><body>
<header><div class="head-inner"><div class="brand-row"><img class="brand-logo" src="./logo.png?v=0.1.18" alt="IDC"><div class="brand-copy"><h1><span>IDC</span> IPTV STUDIO</h1><div class="head-sub">Управление эфиром · редактор M3U · сессия IDC</div></div><div class="language-switch" aria-label="Language"><button type="button" id="langRu" class="active">RU</button><button type="button" id="langEn">EN</button></div></div>
<section class="session-card" aria-label="Состояние сессии IDC"><div class="session-top"><span class="session-pill"><span class="session-dot"></span><span id="sessionState">Подключение…</span></span><span class="session-title">Состояние IDC</span></div>
<div class="session-grid"><div class="session-item"><span class="session-label">Домен потока</span><span class="session-value" id="sessionDomain">—</span></div><div class="session-item"><span class="session-label">Токен</span><span class="session-value" id="sessionToken">Проверяется…</span></div><div class="session-item"><span class="session-label">Последняя проверка</span><span class="session-value" id="sessionCheck">—</span></div><div class="session-item"><span class="session-label">Каналов в источнике</span><span class="session-value" id="sessionChannels">—</span></div></div>
<div class="session-paths"><div class="session-item"><span class="session-label">Исходный плейлист</span><span class="session-value" id="sessionSource">—</span></div><div class="session-item"><span class="session-label">Выходной плейлист</span><span class="session-value" id="sessionOutput">—</span></div></div></section></div></header>
<main>
<section id="accountPanel" style="margin:0 0 18px;padding:16px;border:1px solid var(--line);border-radius:12px;background:var(--panel)">
<div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
<h2 style="font-size:18px;margin:0">Настройки доступа IDC</h2>
<button type="button" id="accountToggle" aria-expanded="false">Открыть настройки</button>
</div>
<div id="accountSettings" hidden style="margin-top:14px">
<p class="muted" id="accountHint">Укажите данные абонента IDC. Пароль хранится в настройках аддона и не отображается повторно.</p>
<div class="toolbar">
<label style="flex:1;min-width:180px">Сервер IDC<input id="idcHost" autocomplete="url" placeholder="iptvn.idc.md"></label>
<label style="flex:1;min-width:180px">Логин IDC<input id="idcLogin" autocomplete="username" placeholder="Логин IDC"></label>
<label style="flex:1;min-width:180px">Пароль IDC<input id="idcPassword" type="password" autocomplete="new-password" placeholder="Оставьте пустым, чтобы не менять"></label>
<label class="sort-toggle"><input type="checkbox" id="showIdcPassword"> Показать пароль</label>
</div>
<div class="toolbar"><button type="button" class="primary" id="saveIdcSettings">Сохранить данные IDC</button><span class="muted" id="accountStatus"></span></div>
</div>
</section>
<section class="preview-panel" aria-label="Просмотр каналов">
<h2 style="font-size:18px;margin:0 0 12px">Просмотр канала</h2>
<div class="preview-layout"><div class="preview-video-wrap"><video id="previewVideo" controls playsinline preload="none"></video><div class="preview-placeholder" id="previewPlaceholder">Выберите канал в списке</div><div class="preview-nav-overlay"><button type="button" id="previewPrev" title="Предыдущий канал">← Предыдущий</button><button type="button" id="previewNext" title="Следующий канал">Следующий →</button></div></div>
<div class="preview-info"><div class="preview-title" id="previewTitle">Канал не выбран</div><div class="preview-url" id="previewUrl"></div><div class="preview-controls"><button type="button" id="previewHide" disabled>Скрыть канал</button><button type="button" id="previewDelete" style="background:#48252b;border-color:#87404a" disabled>Удалить канал</button></div><div class="preview-error" id="previewStatus" role="status">Выбери канал для проверки.</div><p class="muted" style="font-size:12px">Скрытие исключает канал из выходного плейлиста, но сохраняет его в исходном. Удаление убирает канал из исходного плейлиста. Для сохранения нажми «Применить изменения».</p></div></div></section>
<div class="toolbar"><input id="search" placeholder="Поиск по названию, группе, tvg-id…"><button type="button" id="toggleChannelsBtn" aria-expanded="true">Свернуть список каналов</button><label class="sort-toggle"><input type="checkbox" id="sortNumber" checked> По номеру</label><label class="sort-toggle"><input type="checkbox" id="sortName"> По названию</label><button id="reload">Перечитать исходный файл</button><button id="add">Добавить канал</button><button type="button" id="renameGroupBtn">Переименовать группу</button><button class="primary" id="save">Применить изменения</button><button type="button" id="clearDatabaseBtn" style="background:#48252b;border-color:#87404a">Очистить базу данных</button></div>
<div id="status">Загрузка каналов…</div><div id="channelTableWrap" class="tablewrap"><table><thead><tr><th><button type="button" id="groupSelectedBtn" style="padding:4px 8px;font-size:12px;min-width:0;white-space:nowrap">Группа</button></th><th></th><th>Название</th><th>Группа</th><th>tvg-id</th><th>URL потока</th><th>Скрыть</th><th>Удалить</th><th>Порядок</th></tr></thead><tbody id="rows"></tbody></table></div>
<p class="muted">«Применить» сохраняет изменения в исходный файл. Перед записью создаётся резервная копия .bak.</p>
<section style="margin:18px 0;padding:14px;border:1px solid var(--line);border-radius:10px;background:var(--panel)">
<h2 style="font-size:18px;margin:0 0 12px">Фоновое сканирование IDC</h2>
<div class="toolbar"><label>С номера <input id="scanStart" type="number" min="1" max="10000" value="1" style="width:100px"></label><label>По номер <input id="scanEnd" type="number" min="1" max="10000" value="1000" style="width:100px"></label><label>Пауза, мс <input id="scanDelay" type="number" min="100" max="5000" value="300" style="width:100px"></label><button class="primary" id="scanStartBtn">Начать сканирование</button><button id="scanStopBtn" disabled>Остановить</button></div>
<div id="scanStatus" class="muted">Сканирование не запущено</div><div style="height:8px;background:#111827;border-radius:8px;overflow:hidden;margin:8px 0 14px"><div id="scanProgress" style="height:8px;width:0%;background:var(--accent)"></div></div>
<div class="toolbar"><strong>Найденные каналы</strong><button type="button" id="toggleScanRowsBtn" aria-expanded="true">Свернуть найденные каналы</button><button id="scanNamesSaveBtn">Сохранить названия</button><button id="scanAddBtn" disabled>Добавить выбранные в список</button></div><p class="muted">Названия можно исправить в таблице и сохранить для следующих сканирований.</p>
<div id="scanRowsWrap" class="tablewrap"><table style="min-width:600px"><thead><tr><th>Выбрать</th><th>Номер IDC</th><th>Логотип</th><th>Название</th><th>Проверенный URL</th></tr></thead><tbody id="scanRows"></tbody></table></div>
<p class="muted">Найденные каналы сначала добавляются в таблицу редактора. Чтобы записать их в исходный M3U и обновить выходной плейлист, нажмите «Применить изменения».</p>
</section>
<section style="margin:18px 0;padding:14px;border:1px solid var(--line);border-radius:10px;background:var(--panel)">
<h2 style="font-size:18px;margin:0 0 12px">Ручное удаление каналов по домену</h2>
<p class="muted">Введите домен потока, чтобы найти все каналы с этим доменом. Выберите нужные каналы и удалите вручную. Автоудаление не используется.</p>
<div class="toolbar"><label style="flex:1;min-width:260px">Домен потока<input id="manualDomainFilter" placeholder="stream8.cinerama.uz"></label><button class="primary" id="manualDomainFilterBtn">Фильтровать</button><button id="manualDomainResetBtn">Сбросить</button></div>
<div class="toolbar"><strong id="manualDomainCount">Введите домен для поиска</strong><label class="sort-toggle"><input type="checkbox" id="manualDomainSelectAll"> Выбрать все найденные</label><button id="manualDomainDeleteBtn" disabled>Удалить выбранные каналы</button></div>
<div class="tablewrap"><table style="min-width:700px"><thead><tr><th>Выбрать</th><th>Канал</th><th>Группа</th><th>Домен</th><th>URL потока</th></tr></thead><tbody id="manualDomainRows"></tbody></table></div>
</section>
<section style="margin:18px 0;padding:14px;border:1px solid var(--line);border-radius:10px;background:var(--panel)">
<h2 style="font-size:18px;margin:0 0 12px">Проверка мёртвых ссылок</h2>
<p class="muted">Проверяет URL потоков из исходного M3U. Проверка только читает ссылки и не меняет плейлист.</p>
<div class="toolbar">
<label style="flex:1;min-width:220px">Проверять только домены (через запятую, пусто = все)<input id="deadIncludeDomains" placeholder="example.com, cdn.example.net"></label>
<label style="flex:1;min-width:220px">Исключить домены<input id="deadExcludeDomains" placeholder="ads.example.com, old.example.net"></label>
</div>
<div class="toolbar">
<label>Автоскан, часов (0 = выключен)<input id="deadInterval" type="number" min="0" max="720" value="0" style="width:130px"></label>
<label class="sort-toggle"><input type="checkbox" id="deadAutoDeleteEnabled"> Включить автоудаление после повторных сканирований</label>
<label>Удалять после<select id="deadAutoDeleteAfter" style="width:100px"><option value="3">3 сканирований</option><option value="4">4 сканирований</option><option value="5">5 сканирований</option></select></label>
<label class="sort-toggle"><input type="checkbox" id="deadAutoDeleteAuth"> Учитывать ошибки авторизации (401/403)</label>
<label class="sort-toggle"><input type="checkbox" id="deadAutoDeleteServer"> Учитывать ошибки сервера (5xx)</label>
<label class="sort-toggle"><input type="checkbox" id="deadAutoDeleteNetwork"> Учитывать ошибки сети и тайм-ауты</label>
<button id="deadSettingsSaveBtn">Сохранить настройки проверки</button>
</div>
<p class="muted">Автоудаление включается отдельно. Выберите, какие ошибки считать основанием для удаления: 401/403, HTTP 5xx и сетевые сбои/тайм-ауты. Для выбранных типов ошибка должна повториться 3–5 полных сканирований подряд. Эти ошибки могут быть временными или связаны с авторизацией, поэтому включайте их осознанно. HTTP 200/206 сбрасывает счётчик. Перед удалением создаётся резервная копия .bak.</p>
<div class="toolbar"><button class="primary" id="deadStartBtn">Проверить ссылки</button><button id="deadStopBtn" disabled>Остановить</button><button id="deadDeleteBtn" disabled>Удалить выбранные проблемные каналы</button><span id="deadStatus" class="muted">Проверка не запускалась</span></div>
<div style="height:8px;background:#111827;border-radius:8px;overflow:hidden;margin:8px 0 14px"><div id="deadProgress" style="height:8px;width:0%;background:var(--accent)"></div></div>
<div class="toolbar"><strong>Результаты проверки</strong><button type="button" id="toggleDeadRowsBtn" aria-expanded="true">Свернуть результаты проверки</button><label class="sort-toggle"><input type="checkbox" id="deadOnlyBad" checked> Только проблемные</label><label class="sort-toggle"><input type="checkbox" id="deadSelectAll"> Выбрать все проблемные</label></div>
<div id="deadRowsWrap" class="tablewrap"><table style="min-width:760px"><thead><tr><th>Выбрать</th><th>Канал</th><th>HTTP</th><th>Результат</th><th>URL</th></tr></thead><tbody id="deadRows"></tbody></table></div>
</section></main>
<script>
let channels=[]; let sourceInfo={}; let newCounter=0; let scanNameDraft={}; let initialSortApplied=false;
let channelsCollapsed=localStorage.getItem('idc-channels-collapsed')==='1';
const base=location.pathname.replace(/\/?$/,'/');
const api=(path,opts={})=>fetch(base+'api/'+path,opts);

const I18N={"Очистить базу данных":"Clear database",
"Ручное удаление каналов по домену":"Manual channel deletion by domain","Введите домен потока, чтобы найти все каналы с этим доменом. Выберите нужные каналы и удалите вручную. Автоудаление не используется.":"Enter a stream domain to find all channels using it. Select the channels you want and delete them manually. Automatic deletion is not used.","Домен потока":"Stream domain","Фильтровать":"Filter","Сбросить":"Reset","Введите домен для поиска":"Enter a domain to search","Выбрать все найденные":"Select all found","Удалить выбранные каналы":"Delete selected channels","Найдено каналов:":"Channels found:","Сначала выберите каналы":"Select channels first","Удалено каналов:":"Channels deleted:","Проверка мёртвых ссылок":"Dead-link checker","Проверяет URL потоков из исходного M3U. Проверка только читает ссылки и не меняет плейлист.":"Checks stream URLs from the source M3U. Scanning alone does not change the playlist.","Проверять только домены (через запятую, пусто = все)":"Only check these domains (comma-separated; blank = all)","Исключить домены":"Exclude domains","Автоскан, часов (0 = выключен)":"Auto scan interval, hours (0 = off)","Удаление проблемных ссылок":"Delete broken links","Ручное":"Manual","Автоматическое (только HTTP 404/410 и пустые URL)":"Automatic (HTTP 404/410 and empty URLs only)","Сохранить настройки проверки":"Save scan settings","Удалить выбранные проблемные каналы":"Delete selected broken channels","Выбрать все проблемные":"Select all broken","Только проблемные":"Broken only","Автоудаление затрагивает исходный M3U только для HTTP 404/410 и каналов без URL. Перед изменением создаётся резервная копия .bak. Ответы 401/403 и временные ошибки автоматически не удаляются.":"Auto-delete changes the source M3U only for HTTP 404/410 and channels without URLs. A .bak backup is created first. 401/403 and temporary errors are never auto-deleted.",
"Свернуть список каналов":"Collapse channel list","Развернуть список каналов":"Expand channel list",
"Свернуть найденные каналы":"Collapse found channels","Развернуть найденные каналы":"Expand found channels",
"Свернуть результаты проверки":"Collapse scan results","Развернуть результаты проверки":"Expand scan results",
"Управление эфиром · редактор M3U · сессия IDC":"Broadcast control · M3U editor · IDC session",
"Настройки доступа IDC":"IDC access settings","Открыть настройки":"Open settings","Скрыть настройки":"Hide settings","Укажите данные абонента IDC. Пароль хранится в настройках аддона и не отображается повторно.":"Enter your IDC subscriber credentials. The password is stored in add-on settings and is not shown again.","Сервер IDC":"IDC server","Логин IDC":"IDC login","Пароль IDC":"IDC password","Логин":"Login","Показать пароль":"Show password","Сохранить данные IDC":"Save IDC credentials","Оставьте пустым, чтобы не менять":"Leave blank to keep the current password","Данные IDC сохранены. Обновляю сессию…":"IDC credentials saved. Refreshing session…","Сначала укажите логин и пароль IDC.":"Enter your IDC login and password first.",
"Состояние сессии IDC":"IDC session status","Подключение…":"Connecting…","Состояние IDC":"IDC status","Домен потока":"Stream domain","Токен":"Token","Проверяется…":"Checking…","Последняя проверка":"Last check","Каналов в источнике":"Channels in source","Исходный плейлист":"Source playlist","Выходной плейлист":"Output playlist",
"Поиск по названию, группе, tvg-id…":"Search by name, group, tvg-id…","По номеру":"By number","По названию":"By name","Перечитать исходный файл":"Reload source file","Добавить канал":"Add channel","Применить изменения":"Apply changes","Загрузка каналов…":"Loading channels…","№":"No.","Логотип / ссылка / файл":"Logo / URL / file","Название":"Name","Группа":"Group","URL потока":"Stream URL","Скрыть":"Hide","Удалить":"Delete","Порядок":"Order","«Применить» сохраняет изменения в исходный файл. Перед записью создаётся резервная копия .bak.":"“Apply” saves changes to the source file. A .bak backup is created before writing.",
"Фоновое сканирование IDC":"IDC background scanner","С номера":"From","По номер":"To","Пауза, мс":"Delay, ms","Начать сканирование":"Start scan","Остановить":"Stop","Сканирование не запущено":"Scan not started","Найденные каналы":"Found channels","Сохранить названия":"Save names","Добавить выбранные в список":"Add selected to list","Названия можно исправить в таблице и сохранить для следующих сканирований.":"You can edit channel names in the table and save them for future scans.","Выбрать":"Select","Номер IDC":"IDC number","Проверенный URL":"Verified URL","Найденные каналы сначала добавляются в таблицу редактора. Чтобы записать их в исходный M3U и обновить выходной плейлист, нажмите «Применить изменения».":"Found channels are first added to the editor table. To write them to the source M3U and update the output playlist, click “Apply changes”.",
"Нет логотипа":"No logo","Загрузить":"Upload","Выше":"Move up","Ниже":"Move down","Скрыть канал":"Hide channel","Показать":"Show","Канал скрыт из итогового плейлиста. Нажмите «Применить изменения» для сохранения.":"Channel hidden from the final playlist. Click “Apply changes” to save.","Канал возвращён в итоговый плейлист. Нажмите «Применить изменения» для сохранения.":"Channel restored to the final playlist. Click “Apply changes” to save.","Удалить канал из выходного плейлиста":"Remove channel from output playlist","Активна":"Active","Не активен":"Inactive","Активен":"Active","Статус неизвестен":"Unknown status","Ещё не проверялся":"Not checked yet",
"Читаю исходный плейлист…":"Reading source playlist…","Плейлист загружен · каналов:":"Playlist loaded · channels:","Ошибка:":"Error:","Добавлен новый канал. Укажите название и URL потока, затем нажмите «Применить».":"New channel added. Enter its name and stream URL, then click “Apply”.","Новый канал":"New channel","Сохраняю правки и создаю выходной M3U…":"Saving changes and creating output M3U…","Применено:":"Applied:","резервная копия:":"backup:","выходной файл:":"output file:","каналов:":"channels:","скрыто:":"hidden:","удалено:":"deleted:","Ошибка сохранения:":"Save error:","Логотип больше 2 МБ":"Logo is larger than 2 MB","Ошибка загрузки":"Upload error","Собственный логотип загружен. Нажмите «Применить изменения», чтобы записать его в M3U.":"Custom logo uploaded. Click “Apply changes” to write it to the M3U.","Ошибка загрузки логотипа:":"Logo upload error:","Загруженный логотип удалён. Нажмите «Применить изменения», чтобы сохранить исходный логотип в M3U.":"Uploaded logo removed. Click “Apply changes” to restore the original logo in the M3U.","Ошибка удаления логотипа:":"Logo deletion error:",
"Проверено ":"Checked "," из ":" of "," · найдено:":" · found:"," · текущий номер:":" · current number:","Завершено. Проверено:":"Completed. Checked:","Ошибка статуса":"Status error","Ошибка запуска:":"Start error:","Не удалось запустить":"Could not start","Сохранено названий:":"Names saved:","Ошибка: ":"Error: ","Добавлено из сканирования:":"Added from scan:","Найдено сканированием IDC":"Found by IDC scan","Общие":"General","Для записи в исходный M3U нажмите «Применить изменения».":"Click “Apply changes” to write them to the source M3U.","Ошибка удаления":"Deletion error","Ошибка загрузки":"Loading error","Ошибка сохранения":"Save error",
"Ожидание авторизации":"Waiting for authentication","Логотип":"Logo","Ошибка сессии:":"Session error:","Нет активной сессии IDC. Дождитесь авторизации и запустите сканирование снова.":"No active IDC session. Wait for authentication and start the scan again.",
"Укажите файл внутри папки www, например www/idc_template.m3u или /config/www/idc_template.m3u":"Choose a file inside the www folder, for example www/idc_template.m3u or /config/www/idc_template.m3u",
"Исходный и выходной файлы должны быть разными":"Source and output files must be different","Не удалось определить адрес Home Assistant для ссылки логотипа":"Could not determine the Home Assistant address for the logo URL",
"Поддерживаются только PNG, JPG, WEBP и GIF":"Only PNG, JPG, WEBP and GIF are supported","Некорректные данные изображения":"Invalid image data","Размер логотипа должен быть не больше 2 МБ":"Logo size must not exceed 2 MB",
"Содержимое файла не соответствует формату изображения":"File contents do not match the image format","IDC channel_list вернул HTTP ":"IDC channel_list returned HTTP ",
"IDC channel_list не содержит каналов с полями id/name":"IDC channel_list contains no channels with id/name fields",
"Укажите логин и пароль IDC в настройках аддона":"Enter your IDC login and password in the add-on settings",
"IDC login вернул HTTP ":"IDC login returned HTTP ","IDC API не вернул токен сессии":"IDC API did not return a session token",
"IDC get_url вернул HTTP ":"IDC get_url returned HTTP ","В ответе IDC get_url не найден ticket":"No ticket found in the IDC get_url response",
"Получение index.m3u8 вернуло HTTP ":"Fetching index.m3u8 returned HTTP ","Не удалось получить ss из index.m3u8":"Could not retrieve ss from index.m3u8",
"Новый токен IDC не прошёл проверку live1.m3u8":"The new IDC token failed the live1.m3u8 check",
"Активна, токен обновлён":"Active, token refreshed","Нет активной сессии IDC":"No active IDC session",
"Исходный M3U не найден:":"Source M3U not found:","Положите свой файл в /homeassistant/www и проверьте настройку.":"Place your file in /homeassistant/www and check the setting.",
"Логотип IDC недоступен:":"IDC logo unavailable:","Размер запроса превышает допустимый лимит":"Request size exceeds the allowed limit",
"Не указан корректный канал":"No valid channel specified","Канал не найден. Сначала обновите список.":"Channel not found. Reload the list first.",
"Диапазон должен быть от 1 до 10000, максимум 10000 номеров":"Range must be from 1 to 10000, with a maximum of 10000 numbers",
"Пауза должна быть от 100 до 5000 мс":"Delay must be from 100 to 5000 ms","Сканирование уже выполняется":"A scan is already running",
"Ожидается словарь CID → название":"Expected a CID → name dictionary","Неизвестный API endpoint":"Unknown API endpoint",
"Некорректный размер запроса":"Invalid request size","В запросе отсутствует список каналов":"The request does not contain a channel list",
"Повторяется идентификатор канала":"Duplicate channel ID","Некорректное значение поля ":"Invalid field value ",
"не создавалась (исходник отсутствовал)":"not created (source file did not exist)"
};
let currentLanguage=localStorage.getItem('idc-iptv-language')||'ru';
const textNodeOriginals=new WeakMap();
const attributeOriginals=new WeakMap();
function tr(value){
 let out=String(value??'');
 if(currentLanguage==='en'){
  for(const [ru,en] of Object.entries(I18N).sort((a,b)=>b[0].length-a[0].length))out=out.split(ru).join(en);
 }
 return out;
}
function translatePage(){
 const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
 let node;
 while((node=walker.nextNode())){
  if(node.parentElement?.closest('script,style'))continue;
  if(!textNodeOriginals.has(node))textNodeOriginals.set(node,node.nodeValue);
  node.nodeValue=tr(textNodeOriginals.get(node));
 }
 document.querySelectorAll('[placeholder],[aria-label],[title]').forEach(el=>{
  for(const attr of ['placeholder','aria-label','title']){
   if(!el.hasAttribute(attr))continue;
   let originals=attributeOriginals.get(el);
   if(!originals){originals={};attributeOriginals.set(el,originals);}
   if(!(attr in originals))originals[attr]=el.getAttribute(attr);
   el.setAttribute(attr,tr(originals[attr]));
  }
 });
 document.getElementById('langRu')?.classList.toggle('active',currentLanguage==='ru');
 document.getElementById('langEn')?.classList.toggle('active',currentLanguage==='en');
 document.documentElement.lang=currentLanguage;
}
document.getElementById('clearDatabaseBtn').onclick=async()=>{
 if(!confirm('Очистить базу данных редактора? Будут удалены сохранённые правки, названия каналов сканирования, каталог, история проверок и загруженные логотипы. Исходный M3U, выходной плейлист, логин, пароль и настройки сохранятся.'))return;
 const button=document.getElementById('clearDatabaseBtn');button.disabled=true;status('Очищаю базу данных…');
 try{const r=await api('database/clear',{method:'POST'});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка очистки');status('База данных очищена. Исходный плейлист и настройки сохранены.');await load();await refreshScan();await refreshDeadScan();}
 catch(e){status('Ошибка очистки базы данных: '+e.message)}
 finally{button.disabled=false}
};
function setLanguage(lang){
 localStorage.setItem('idc-iptv-language',lang==='en'?'en':'ru');
 location.reload();
}
const listCollapseState={
 channels:localStorage.getItem('idc-channels-collapsed')==='1',
 scan:localStorage.getItem('idc-scan-rows-collapsed')==='1',
 dead:localStorage.getItem('idc-dead-rows-collapsed')==='1'
};
function updateListCollapse(key,wrapId,buttonId,label){
 const collapsed=listCollapseState[key];
 const wrap=document.getElementById(wrapId),button=document.getElementById(buttonId);
 wrap.hidden=collapsed;
 button.textContent=tr(collapsed?'Развернуть '+label:'Свернуть '+label);
 button.setAttribute('aria-expanded',String(!collapsed));
}
function updateAllListCollapses(){
 updateListCollapse('channels','channelTableWrap','toggleChannelsBtn','список каналов');
 updateListCollapse('scan','scanRowsWrap','toggleScanRowsBtn','найденные каналы');
 updateListCollapse('dead','deadRowsWrap','toggleDeadRowsBtn','результаты проверки');
}
function setListCollapsed(key,storageKey){
 listCollapseState[key]=!listCollapseState[key];
 if(key==='channels')channelsCollapsed=listCollapseState.channels;
 localStorage.setItem(storageKey,listCollapseState[key]?'1':'0');
 updateAllListCollapses();
}
function updateChannelCollapse(){
 listCollapseState.channels=channelsCollapsed;
 updateAllListCollapses();
}
document.getElementById('toggleChannelsBtn').onclick=()=>setListCollapsed('channels','idc-channels-collapsed');
document.getElementById('toggleScanRowsBtn').onclick=()=>setListCollapsed('scan','idc-scan-rows-collapsed');
document.getElementById('toggleDeadRowsBtn').onclick=()=>setListCollapsed('dead','idc-dead-rows-collapsed');
updateChannelCollapse();
document.getElementById('langRu').onclick=()=>setLanguage('ru');
document.getElementById('langEn').onclick=()=>setLanguage('en');
document.getElementById('accountToggle').onclick=()=>{
 const box=document.getElementById('accountSettings');box.hidden=!box.hidden;
 const open=!box.hidden;document.getElementById('accountToggle').textContent=tr(open?'Скрыть настройки':'Открыть настройки');
 document.getElementById('accountToggle').setAttribute('aria-expanded',String(open));
};
document.getElementById('showIdcPassword').onchange=e=>{document.getElementById('idcPassword').type=e.target.checked?'text':'password'};
async function loadIdcSettings(){
 try{const r=await api('settings');const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка');
 document.getElementById('idcHost').value=d.host||'iptvn.idc.md';
 document.getElementById('idcLogin').value=d.login||'';
 document.getElementById('idcPassword').value='';
 document.getElementById('idcPassword').placeholder=d.password_set?'•••••••• (сохранён)':'Введите пароль IDC';
 }catch(e){document.getElementById('accountStatus').textContent=tr('Ошибка: ')+e.message}
}
document.getElementById('saveIdcSettings').onclick=async()=>{
 const host=document.getElementById('idcHost').value.trim(),login=document.getElementById('idcLogin').value.trim(),password=document.getElementById('idcPassword').value;
 if(!login||(!password&&!document.getElementById('idcPassword').placeholder.includes('сохранён'))){document.getElementById('accountStatus').textContent=tr('Сначала укажите логин и пароль IDC.');return}
 const statusEl=document.getElementById('accountStatus');statusEl.textContent=tr('Сохраняю…');
 try{const r=await api('settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({host,login,password})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка сохранения');
 document.getElementById('idcPassword').value='';document.getElementById('idcPassword').placeholder='•••••••• (сохранён)';
 statusEl.textContent=tr('Данные IDC сохранены. Обновляю сессию…');await load();
 }catch(e){statusEl.textContent=tr('Ошибка сохранения: ')+e.message}
};

const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function status(s){document.getElementById('status').textContent=tr(s)}
function field(c,k,cls=''){return '<input class="'+cls+'" data-id="'+c.id+'" data-key="'+k+'" value="'+esc(c[k]||'')+'">'}
function render(){
 const pageScrollY=window.scrollY;
 const channelWrap=document.getElementById('channelTableWrap');
 const tableScrollTop=channelWrap.scrollTop,tableScrollLeft=channelWrap.scrollLeft;
 const q=document.getElementById('search').value.toLowerCase(); const tbody=document.getElementById('rows'); tbody.innerHTML='';
 channels.forEach((c,i)=>{
  if(q&&!([c.title,c.group,c.tvg_id].join(' ').toLowerCase().includes(q)))return;
  const tr=document.createElement('tr'); if(c.hidden)tr.className='hiddenrow';
  tr.innerHTML='<td class="num"><label style="display:flex;align-items:center;gap:7px"><input type="checkbox" class="group-pick" data-id="'+esc(c.id)+'" aria-label="Выбрать для группировки" style="width:auto;min-width:16px;margin:0"><span>'+(Number.isFinite(channelNumber(c))?channelNumber(c):i+1)+'</span></label></td><td class="logo">'+(c.logo?'<img loading="lazy" src="'+esc(c.logo)+'" onerror="this.style.visibility=\'hidden\'">':'<div class="logo-empty">Нет логотипа</div>')+'<div class="logo-tools">'+field(c,'logo','logo-url')+'<label class="logo-upload">Загрузить<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" data-logo-file="'+esc(c.id)+'"></label>'+(c.custom_logo?'<button type="button" class="logo-delete" data-logo-delete="'+esc(c.id)+'">Удалить</button>':'')+'</div></td>'+
   '<td>'+field(c,'title','title')+'</td><td>'+field(c,'group','group')+'</td><td>'+field(c,'tvg_id')+'</td><td>'+field(c,'url','url')+'</td>'+
   '<td class="check"><input type="checkbox" data-id="'+c.id+'" data-key="hidden" '+(c.hidden?'checked':'')+' aria-label="Скрыть канал"></td>'+
   '<td class="check"><input type="checkbox" data-id="'+c.id+'" data-key="deleted" '+(c.deleted?'checked':'')+' aria-label="Удалить канал из выходного плейлиста"></td>'+
    '<td class="actions"><button data-move="-1" data-id="'+c.id+'" title="Выше">↑</button><button data-move="1" data-id="'+c.id+'" title="Ниже">↓</button></td>';
  tbody.appendChild(tr);
 });
 translatePage();
 requestAnimationFrame(()=>{window.scrollTo(0,pageScrollY);channelWrap.scrollTop=tableScrollTop;channelWrap.scrollLeft=tableScrollLeft;});
}
function collect(){
 document.querySelectorAll('[data-id][data-key]').forEach(el=>{
  const c=channels.find(x=>x.id===el.dataset.id);if(!c)return;
  c[el.dataset.key]=el.type==='checkbox'?el.checked:el.value;
 });
}
// Объединяет каналы с одинаковым group в непрерывные блоки.
// Порядок групп определяется первым появлением, порядок каналов внутри группы сохраняется.
function normalizeGroupOrder(){
 const groups=new Map(), ordered=[];
 channels.forEach(c=>{
  const name=String(c.group||'').trim();
  if(!name){ordered.push(c);return;}
  if(!groups.has(name)){const block=[];groups.set(name,block);ordered.push(block);}
  groups.get(name).push(c);
 });
 channels=ordered.flatMap(item=>Array.isArray(item)?item:[item]);
}
document.getElementById('rows').addEventListener('change',e=>{const key=e.target.dataset.key;if(!key)return;const c=channels.find(x=>x.id===e.target.dataset.id);if(c)c[key]=e.target.type==='checkbox'?e.target.checked:e.target.value;if(key==='group'&&c){collect();normalizeGroupOrder();render();status('Каналы с одинаковым тегом группы собраны вместе. Названия каналов не изменены. Нажмите «Применить изменения».');return;}if(key==='hidden'&&c){e.target.closest('tr')?.classList.toggle('hiddenrow',c.hidden);if(c.hidden&&previewId===c.id)previewStep(1);}if(key==='deleted'&&c&&c.deleted&&previewId===c.id)previewStep(1);});
document.getElementById('rows').addEventListener('input',e=>{if(e.target.dataset.key){const c=channels.find(x=>x.id===e.target.dataset.id);if(c)c[e.target.dataset.key]=e.target.value}});

document.getElementById('rows').addEventListener('change',async e=>{
 const file=e.target.closest('[data-logo-file]')?.files?.[0];if(!file)return;
 const id=e.target.dataset.logoFile;if(file.size>2*1024*1024){status('Логотип больше 2 МБ');e.target.value='';return;}
 const reader=new FileReader();reader.onload=async()=>{try{const r=await api('channel-logo/upload',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,data_url:reader.result})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка загрузки');const c=channels.find(x=>x.id===id);if(c){c.logo=d.logo;c.custom_logo=true;}render();status('Собственный логотип загружен. Нажмите «Применить изменения», чтобы записать его в M3U.')}catch(err){status('Ошибка загрузки логотипа: '+err.message)} };reader.readAsDataURL(file);
});
document.getElementById('rows').addEventListener('click',async e=>{
 const preview=e.target.closest('[data-preview]');if(preview){collect();const c=channels.find(x=>x.id===preview.dataset.preview);if(c)playChannel(c);return;}
 const del=e.target.closest('[data-logo-delete]');if(del){const id=del.dataset.logoDelete;try{const r=await api('channel-logo/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка удаления');const c=channels.find(x=>x.id===id);if(c){c.logo=d.logo||'';c.custom_logo=false;}render();status('Загруженный логотип удалён. Нажмите «Применить изменения», чтобы сохранить исходный логотип в M3U.')}catch(err){status('Ошибка удаления логотипа: '+err.message)}return;}
 const b=e.target.closest('[data-move]');if(!b)return;collect();
 const i=channels.findIndex(x=>x.id===b.dataset.id),j=i+Number(b.dataset.move);
 if(i<0||j<0||j>=channels.length)return;[channels[i],channels[j]]=[channels[j],channels[i]];render();
});
let previewId=null, previewHls=null;
const previewVideo=document.getElementById('previewVideo');
function stopPreview(){if(previewHls){previewHls.destroy();previewHls=null;}previewVideo.pause();previewVideo.removeAttribute('src');previewVideo.load();previewId=null;document.getElementById('previewTitle').textContent='Канал не выбран';document.getElementById('previewUrl').textContent='';document.getElementById('previewPlaceholder').style.display='block';document.getElementById('previewDelete').disabled=true;document.getElementById('previewHide').disabled=true;document.getElementById('previewHide').textContent='Скрыть канал';document.getElementById('previewStatus').textContent='Просмотр остановлен.';}
function currentPreview(){return channels.find(c=>c.id===previewId)||null;}
function playChannel(c){if(!c||!c.url){document.getElementById('previewStatus').textContent='У канала отсутствует URL потока.';return;}if(previewHls){previewHls.destroy();previewHls=null;}previewVideo.pause();previewVideo.removeAttribute('src');previewVideo.load();previewId=c.id;document.getElementById('previewTitle').textContent=c.title||'Без названия';try{const shown=new URL(c.url);shown.search='';document.getElementById('previewUrl').textContent=shown.origin+shown.pathname;}catch(_){document.getElementById('previewUrl').textContent='IDC stream';}document.getElementById('previewPlaceholder').style.display='none';document.getElementById('previewDelete').disabled=false;document.getElementById('previewHide').disabled=false;document.getElementById('previewHide').textContent=c.hidden?'Показать канал':'Скрыть канал';document.getElementById('previewStatus').textContent='Подключение через защищённый прокси IDC…';const url=c.url.trim();const proxied=streamProxyUrl(url);const start=()=>{const p=previewVideo.play();if(p&&p.catch)p.catch(()=>{document.getElementById('previewStatus').textContent='Поток загружен. Нажми ▶ в плеере, если автовоспроизведение заблокировано.';});};const useNative=()=>{previewVideo.src=proxied;previewVideo.onloadedmetadata=()=>{document.getElementById('previewStatus').textContent='Видео воспроизводится.';};previewVideo.onerror=()=>{document.getElementById('previewStatus').textContent='Не удалось воспроизвести поток. Проверьте активность сессии IDC и доступность канала.';};start();};if(!/\.m3u8(?:$|[?#])/i.test(url)&&!/m3u8/i.test(url)){useNative();return;}hlsReady.then(()=>{if(previewId!==c.id)return;if(window.Hls&&window.Hls.isSupported()){previewHls=new Hls({enableWorker:true,lowLatencyMode:false,manifestLoadingTimeOut:15000,levelLoadingTimeOut:15000,fragLoadingTimeOut:20000});previewHls.loadSource(proxied);previewHls.attachMedia(previewVideo);previewHls.on(Hls.Events.MANIFEST_PARSED,()=>{document.getElementById('previewStatus').textContent='Плейлист загружен, запускаю видео…';start();});previewHls.on(Hls.Events.ERROR,(_event,data)=>{if(data.fatal){document.getElementById('previewStatus').textContent='Ошибка воспроизведения: '+(data.details||data.type||'ошибка потока');previewHls.destroy();previewHls=null;}});return;}if(previewVideo.canPlayType('application/vnd.apple.mpegurl')){useNative();return;}document.getElementById('previewStatus').textContent='Этот браузер не поддерживает HLS-видео.';}).catch(err=>{document.getElementById('previewStatus').textContent='Не удалось загрузить модуль видеоплеера: '+err.message;});}
function streamProxyUrl(url){const clean=new URL(url,window.location.href);clean.searchParams.delete('ss');clean.hash='';const bytes=new TextEncoder().encode(clean.href);let binary='';bytes.forEach(b=>binary+=String.fromCharCode(b));const encoded=btoa(binary).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');return './api/stream?u='+encodeURIComponent(encoded);}
function previewStep(direction){const currentIndex=channels.findIndex(c=>c.id===previewId);const list=channels.filter(c=>!c.deleted&&!c.hidden&&c.url);if(!list.length){stopPreview();document.getElementById('previewStatus').textContent='Нет каналов для просмотра.';return;}if(currentIndex>=0){for(let offset=1;offset<=channels.length;offset++){const index=(currentIndex+direction*offset+channels.length)%channels.length;const candidate=channels[index];if(candidate&&!candidate.deleted&&!candidate.hidden&&candidate.url){playChannel(candidate);return;}}}else{const currentListIndex=list.findIndex(c=>c.id===previewId);const nextIndex=currentListIndex<0?(direction>0?0:list.length-1):(currentListIndex+direction+list.length)%list.length;playChannel(list[nextIndex]);}}
document.getElementById('previewPrev').addEventListener('click',()=>previewStep(-1));document.getElementById('previewNext').addEventListener('click',()=>previewStep(1));
document.getElementById('previewHide').addEventListener('click',()=>{const c=currentPreview();if(!c)return;c.hidden=!c.hidden;const oldId=c.id;document.querySelectorAll('[data-id="'+oldId+'"][data-key="hidden"]').forEach(el=>el.checked=c.hidden);render();if(c.hidden){document.getElementById('previewStatus').textContent='Канал скрыт. Перехожу к следующему…';previewStep(1);}else{document.getElementById('previewHide').textContent='Скрыть канал';document.getElementById('previewStatus').textContent='Канал снова доступен в выходном плейлисте. Нажмите «Применить изменения» для сохранения.';}});document.getElementById('previewDelete').addEventListener('click',()=>{const c=currentPreview();if(!c)return;c.deleted=true;const oldId=c.id;document.querySelectorAll('[data-id="'+oldId+'"][data-key="deleted"]').forEach(el=>el.checked=true);render();document.getElementById('previewStatus').textContent='Канал отмечен для удаления. Перехожу к следующему…';previewStep(1);});previewVideo.addEventListener('playing',()=>{document.getElementById('previewStatus').textContent='Видео воспроизводится.';});
const hlsReady=new Promise((resolve,reject)=>{if(window.Hls){resolve();return;}const hlsScript=document.createElement('script');hlsScript.src='https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js';hlsScript.async=true;hlsScript.onload=()=>window.Hls?resolve():reject(new Error('HLS.js не инициализирован'));hlsScript.onerror=()=>reject(new Error('CDN HLS.js недоступен'));document.head.appendChild(hlsScript);});
function channelNumber(c){
 const id=String(c.tvg_id||'').trim();
 if(/^\d+$/.test(id))return Number(id);
 const match=String(c.url||'').match(/\/hls\/(\d+)\//);
 return match?Number(match[1]):Number.POSITIVE_INFINITY;
}
function applySort(mode){
 collect();
 normalizeGroupOrder();
 const blocks=[], seen=new Set();
 channels.forEach(c=>{
  const key=String(c.group||'').trim();
  if(!key){blocks.push([c]);return;}
  if(seen.has(key))return;
  seen.add(key);blocks.push(channels.filter(x=>String(x.group||'').trim()===key));
 });
 const cmp=mode==='number'
  ?(a,b)=>channelNumber(a)-channelNumber(b)||String(a.title||'').localeCompare(String(b.title||''),'ru',{numeric:true,sensitivity:'base'})
  :(a,b)=>String(a.title||'').localeCompare(String(b.title||''),'ru',{numeric:true,sensitivity:'base'});
 blocks.forEach(block=>block.sort(cmp));
 channels=blocks.flat();
 render();
}
document.getElementById('sortNumber').addEventListener('change',e=>{
 const name=document.getElementById('sortName');
 if(e.target.checked){name.checked=false;applySort('number')}else{render()}
});
document.getElementById('sortName').addEventListener('change',e=>{
 const number=document.getElementById('sortNumber');
 if(e.target.checked){number.checked=false;applySort('name')}else{render()}
});
document.getElementById('search').addEventListener('input',render);
async function load(){
 status('Читаю исходный плейлист…');
 try{const r=await api('channels');const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка загрузки');
 channels=d.channels;sourceInfo=d;
 if(!initialSortApplied){channels.sort((a,b)=>channelNumber(a)-channelNumber(b)||String(a.title||'').localeCompare(String(b.title||''),'ru',{numeric:true,sensitivity:'base'}));document.getElementById('sortNumber').checked=true;document.getElementById('sortName').checked=false;initialSortApplied=true;}
 render();
 const state=tr(d.session||'Статус неизвестен');const active=state.includes('Активна');
 const stateEl=document.getElementById('sessionState');stateEl.textContent=state;
 const pill=stateEl.closest('.session-pill');pill.style.background=active?'#123b31':'#42212a';pill.style.color=active?'#86efc1':'#fda4af';pill.style.borderColor=active?'#21634f':'#7f3342';pill.querySelector('.session-dot').style.background=active?'#34d399':'#fb7185';pill.querySelector('.session-dot').style.boxShadow=active?'0 0 9px #34d399':'0 0 9px #fb7185';
 document.getElementById('sessionDomain').textContent=d.domain||'—';
 document.getElementById('sessionToken').textContent=tr(d.token_active?'Активен':'Не активен');
 document.getElementById('sessionCheck').textContent=d.last_ok||tr('Ещё не проверялся');
 document.getElementById('sessionChannels').textContent=channels.length;
 document.getElementById('sessionSource').textContent=d.source||'—';
 document.getElementById('sessionOutput').textContent=d.output||'—';
 status('Плейлист загружен · каналов: '+channels.length);
 }catch(e){status('Ошибка: '+e.message)}
}

document.getElementById('groupSelectedBtn').onclick=()=>{
 const selectedIds=[...document.querySelectorAll('#rows .group-pick:checked')].map(el=>el.dataset.id);
 if(!selectedIds.length){status('Сначала отметьте каналы галочками.');return;}
 collect();
 const groupName=prompt('Введите тег группы для выбранных каналов:');
 if(groupName===null)return;
 const name=groupName.trim();
 if(!name){status('Название группы не указано.');return;}
 const selectedSet=new Set(selectedIds);
 selectedSet.forEach(id=>{const c=channels.find(x=>String(x.id)===id);if(c)c.group=name;});
 normalizeGroupOrder();
 render();
 status('Каналы назначены группе «'+name+'». Все каналы с таким же тегом собраны рядом; названия каналов сохранены отдельно. Нажмите «Применить изменения».');
};
document.getElementById('renameGroupBtn').onclick=()=>{
 collect();
 const selected=[...document.querySelectorAll('#rows .group-pick:checked')].map(el=>channels.find(c=>String(c.id)===el.dataset.id)).filter(Boolean);
 if(!selected.length){status('Отметьте хотя бы один канал нужной группы.');return;}
 const oldNames=[...new Set(selected.map(c=>String(c.group||'').trim()).filter(Boolean))];
 if(oldNames.length!==1){status('Выберите каналы только одной существующей группы.');return;}
 const oldName=oldNames[0];
 if(selected.some(c=>String(c.group||'').trim()!==oldName)){status('Выберите каналы только одной группы.');return;}
 const next=prompt('Новое название группы «'+oldName+'»: ',oldName);
 if(next===null)return;
 const name=next.trim();
 if(!name){status('Название группы не может быть пустым.');return;}
 let count=0;
 channels.forEach(c=>{if(String(c.group||'').trim()===oldName){c.group=name;count++;}});
 normalizeGroupOrder();render();
 status('Группа переименована: «'+oldName+'» → «'+name+'». Каналов: '+count+'. Названия каналов не изменены. Нажмите «Применить изменения».');
};
document.getElementById('reload').onclick=load;
document.getElementById('add').onclick=()=>{collect();channels.push({id:'new-'+(++newCounter),title:'Новый канал',description:'',group:'',logo:'',tvg_id:'',url:'',hidden:false,deleted:false,is_new:true});render();status('Добавлен новый канал. Укажите название, тег группы (если нужен) и URL потока, затем нажмите «Применить». Канал с существующим тегом автоматически встанет в блок этой группы.')};
document.getElementById('save').onclick=async()=>{
 collect();normalizeGroupOrder();status('Сохраняю правки и создаю выходной M3U…');
 try{const r=await api('save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({channels})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка сохранения');status('Применено: '+d.source+' · резервная копия: '+d.backup+' · выходной файл: '+d.output+' · каналов: '+d.exported+' · скрыто: '+d.hidden+' · удалено: '+d.deleted);await load();
 }catch(e){status('Ошибка сохранения: '+e.message)}
};
async function refreshScan(){
 try{
  const r=await api('scan');const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка статуса');
  window.__scanFound=d.found;
  const total=Math.max(0,d.end-d.start+1),pct=total?Math.round(d.checked/total*100):0;
  document.getElementById('scanStatus').textContent=tr(d.running?'Проверено '+d.checked+' из '+total+' · найдено: '+d.found.length+' · текущий номер: '+d.current:(d.error?'Ошибка: '+d.error:(d.finished_at?'Завершено. Проверено: '+d.checked+' · найдено: '+d.found.length:'Сканирование не запущено')));
  document.getElementById('scanProgress').style.width=pct+'%';
  document.getElementById('scanStartBtn').disabled=d.running;document.getElementById('scanStopBtn').disabled=!d.running;
  const body=document.getElementById('scanRows');body.innerHTML='';
  d.found.forEach(c=>{const tr=document.createElement('tr');tr.innerHTML='<td class="check"><input type="checkbox" class="scanPick" data-cid="'+c.cid+'" checked></td><td>'+c.cid+'</td><td><img loading="lazy" src="'+esc(c.logo)+'" alt="Логотип '+c.cid+'" style="width:72px;height:48px;object-fit:contain" onerror="this.style.visibility=\'hidden\'"></td><td><input class="scanTitle" data-cid="'+c.cid+'" value="'+esc(scanNameDraft[c.cid]??c.title)+'" style="min-width:170px"></td><td style="max-width:380px;overflow-wrap:anywhere">'+esc(c.url)+'</td>';body.appendChild(tr)});
  document.getElementById('scanAddBtn').disabled=!d.found.length;
 }catch(e){document.getElementById('scanStatus').textContent=tr('Ошибка: ')+e.message}
}
document.getElementById('scanStartBtn').onclick=async()=>{
 const start=Number(document.getElementById('scanStart').value),end=Number(document.getElementById('scanEnd').value),delay=Number(document.getElementById('scanDelay').value);
 try{const r=await api('scan/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({start,end,delay})});const d=await r.json();if(!r.ok)throw Error(d.error||'Не удалось запустить');await refreshScan()}catch(e){document.getElementById('scanStatus').textContent=tr('Ошибка запуска:')+' '+e.message}
};
document.getElementById('scanStopBtn').onclick=async()=>{await api('scan/stop',{method:'POST'});await refreshScan()};
document.getElementById('scanRows').addEventListener('input',e=>{if(e.target.classList.contains('scanTitle'))scanNameDraft[e.target.dataset.cid]=e.target.value});
document.getElementById('scanNamesSaveBtn').onclick=async()=>{const names={...scanNameDraft};document.querySelectorAll('.scanTitle').forEach(el=>names[el.dataset.cid]=el.value.trim());try{const r=await api('scan/names',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({names})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка');scanNameDraft=names;document.getElementById('scanStatus').textContent=tr('Сохранено названий:')+' '+d.saved}catch(e){document.getElementById('scanStatus').textContent=tr('Ошибка: ')+e.message}};
document.getElementById('scanAddBtn').onclick=()=>{
 collect();const ids=[...document.querySelectorAll('.scanPick:checked')].map(x=>Number(x.dataset.cid));
 const selected=window.__scanFound||[];let count=0;
 ids.forEach(cid=>{const c=selected.find(x=>x.cid===cid);if(!c)return;const exists=channels.some(x=>x.url===c.url||x.tvg_id===String(cid));if(exists)return;channels.push({id:'new-scan-'+cid+'-'+(++newCounter),title:(scanNameDraft[cid]||document.querySelector('.scanTitle[data-cid="'+cid+'"]')?.value||c.title).trim(),description:'Найдено сканированием IDC',group:'Общие',logo:c.logo,tvg_id:String(cid),url:c.url,hidden:false,deleted:false,is_new:true});count++});
 render();status('Добавлено из сканирования: '+count+'. Для записи в исходный M3U нажмите «Применить изменения».');
};
setInterval(refreshScan,1200);refreshScan();async function loadDeadSettings(){
 try{const r=await api('dead-scan/settings');const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка');
  document.getElementById('deadIncludeDomains').value=(d.include_domains||[]).join(', ');
  document.getElementById('deadExcludeDomains').value=(d.exclude_domains||[]).join(', ');
  document.getElementById('deadInterval').value=d.interval_hours??0;
  document.getElementById('deadAutoDeleteEnabled').checked=d.auto_delete_enabled===true;
  document.getElementById('deadAutoDeleteAfter').value=String(d.auto_delete_after||3);
   document.getElementById('deadAutoDeleteAuth').checked=d.auto_delete_auth_errors===true;
   document.getElementById('deadAutoDeleteServer').checked=d.auto_delete_server_errors===true;
   document.getElementById('deadAutoDeleteNetwork').checked=d.auto_delete_network_errors===true;
 }catch(e){document.getElementById('deadStatus').textContent='Ошибка настроек: '+e.message}
}
document.getElementById('deadSettingsSaveBtn').onclick=async()=>{
 const payload={include_domains:document.getElementById('deadIncludeDomains').value,exclude_domains:document.getElementById('deadExcludeDomains').value,interval_hours:Number(document.getElementById('deadInterval').value),auto_delete_enabled:document.getElementById('deadAutoDeleteEnabled').checked,auto_delete_after:Number(document.getElementById('deadAutoDeleteAfter').value),auto_delete_auth_errors:document.getElementById('deadAutoDeleteAuth').checked,auto_delete_server_errors:document.getElementById('deadAutoDeleteServer').checked,auto_delete_network_errors:document.getElementById('deadAutoDeleteNetwork').checked};
 try{const r=await api('dead-scan/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка сохранения');document.getElementById('deadStatus').textContent='Настройки сохранены. Интервал: '+d.interval_hours+' ч · автоудаление: '+(d.auto_delete_enabled?'включено после '+d.auto_delete_after+' сканирований':'выключено');await refreshDeadScan()}catch(e){document.getElementById('deadStatus').textContent='Ошибка настроек: '+e.message}
};
async function refreshDeadScan(){
 try{
  const r=await api('dead-scan');const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка');
  const bad=d.results.filter(x=>!x.ok).length,total=d.total||0,pct=total?Math.round(d.checked/total*100):0;
  document.getElementById('deadStatus').textContent=d.running?'Проверено '+d.checked+' из '+total+' · проблемных: '+bad+' · пропущено: '+(d.skipped||0):(d.error?'Ошибка: '+d.error:(d.finished_at?'Завершено · проверено: '+d.checked+' · проблемных: '+bad+' · удалено: '+(d.deleted||0):'Проверка не запускалась'));
  document.getElementById('deadProgress').style.width=pct+'%';
  document.getElementById('deadStartBtn').disabled=d.running;document.getElementById('deadStopBtn').disabled=!d.running;
  const only=document.getElementById('deadOnlyBad').checked,body=document.getElementById('deadRows');
  const selectedDeadIds=new Set([...body.querySelectorAll('.deadPick:checked')].map(el=>el.dataset.id));
  body.innerHTML='';
  d.results.filter(x=>!only||!x.ok).forEach(x=>{const tr=document.createElement('tr');tr.innerHTML='<td class="check">'+(!x.ok?'<input type="checkbox" class="deadPick" data-id="'+esc(x.id)+'" '+(selectedDeadIds.has(String(x.id))?'checked':'')+'>':'')+'</td><td>'+esc(x.title||'Без названия')+(x.group?' <span class="muted">· '+esc(x.group)+'</span>':'')+'</td><td>'+(x.http??'—')+'</td><td style="color:'+(x.ok?'#86efac':'#fca5a5')+'">'+esc(x.status)+(x.auto_deletable?' · плохих сканирований подряд: '+(x.bad_scans||0):'')+'</td><td style="max-width:460px;overflow-wrap:anywhere">'+esc(x.url||'—')+'</td>';body.appendChild(tr)});
  const visibleDeadPicks=[...body.querySelectorAll('.deadPick')];
  document.getElementById('deadSelectAll').checked=visibleDeadPicks.length>0&&visibleDeadPicks.every(el=>el.checked);
  document.getElementById('deadDeleteBtn').disabled=d.running||!bad;
 }catch(e){document.getElementById('deadStatus').textContent='Ошибка: '+e.message}
}
document.getElementById('deadStartBtn').onclick=async()=>{try{const r=await api('dead-scan/start',{method:'POST'});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка запуска');await refreshDeadScan()}catch(e){document.getElementById('deadStatus').textContent='Ошибка запуска: '+e.message}};
document.getElementById('deadStopBtn').onclick=async()=>{await api('dead-scan/stop',{method:'POST'});await refreshDeadScan()};
document.getElementById('deadOnlyBad').onchange=refreshDeadScan;
document.getElementById('deadSelectAll').onchange=e=>document.querySelectorAll('.deadPick').forEach(x=>x.checked=e.target.checked);
document.getElementById('deadDeleteBtn').onclick=async()=>{
 const ids=[...document.querySelectorAll('.deadPick:checked')].map(x=>x.dataset.id);
 if(!ids.length){document.getElementById('deadStatus').textContent='Сначала отметьте проблемные каналы.';return}
 if(!confirm('Удалить выбранные каналы из исходного M3U? Перед удалением будет создана копия .bak.'))return;
 try{const r=await api('dead-scan/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка удаления');document.getElementById('deadStatus').textContent='Удалено каналов: '+d.deleted+' · резервная копия: '+d.backup;await load();await refreshDeadScan()}catch(e){document.getElementById('deadStatus').textContent='Ошибка удаления: '+e.message}
};
let manualDomainMatches=[];
function manualHost(url){try{return new URL(url,location.href).hostname.toLowerCase().replace(/\.$/,'')}catch(e){return ''}}
function renderManualDomainMatches(){
 const body=document.getElementById('manualDomainRows');body.innerHTML='';
 manualDomainMatches.forEach(c=>{const tr=document.createElement('tr');tr.innerHTML='<td class="check"><input type="checkbox" class="manualDomainPick" data-id="'+esc(c.id)+'"></td><td>'+esc(c.title||'Без названия')+'</td><td>'+esc(c.group||'')+'</td><td>'+esc(manualHost(c.url))+'</td><td style="max-width:420px;overflow-wrap:anywhere">'+esc(c.url||'')+'</td>';body.appendChild(tr)});
 document.getElementById('manualDomainCount').textContent='Найдено каналов: '+manualDomainMatches.length;
 document.getElementById('manualDomainSelectAll').checked=false;
 document.getElementById('manualDomainDeleteBtn').disabled=!manualDomainMatches.length;
}
async function filterManualDomain(){
 const domain=document.getElementById('manualDomainFilter').value.trim().toLowerCase().replace(/^https?:\/\//,'').replace(/\/$/,'').split('/')[0];
 if(!domain){manualDomainMatches=[];renderManualDomainMatches();document.getElementById('manualDomainCount').textContent='Введите домен для поиска';return}
 try{const r=await api('channels');const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка загрузки');manualDomainMatches=(d.channels||[]).filter(c=>{const host=manualHost(c.url);return host===domain||host.endsWith('.'+domain)});renderManualDomainMatches()}
 catch(e){document.getElementById('manualDomainCount').textContent='Ошибка: '+e.message}
}
document.getElementById('manualDomainFilterBtn').onclick=filterManualDomain;
document.getElementById('manualDomainFilter').addEventListener('keydown',e=>{if(e.key==='Enter')filterManualDomain()});
document.getElementById('manualDomainResetBtn').onclick=()=>{document.getElementById('manualDomainFilter').value='';manualDomainMatches=[];renderManualDomainMatches();document.getElementById('manualDomainCount').textContent='Введите домен для поиска'};
document.getElementById('manualDomainSelectAll').onchange=e=>document.querySelectorAll('.manualDomainPick').forEach(x=>x.checked=e.target.checked);
document.getElementById('manualDomainRows').addEventListener('change',e=>{if(e.target.classList.contains('manualDomainPick')){const picks=[...document.querySelectorAll('.manualDomainPick')];document.getElementById('manualDomainSelectAll').checked=picks.length>0&&picks.every(x=>x.checked)}});
document.getElementById('manualDomainDeleteBtn').onclick=async()=>{
 const ids=[...document.querySelectorAll('.manualDomainPick:checked')].map(x=>x.dataset.id);
 if(!ids.length){document.getElementById('manualDomainCount').textContent='Сначала выберите каналы';return}
 if(!confirm('Удалить выбранные каналы из исходного M3U? Перед удалением будет создана резервная копия .bak.'))return;
 try{const r=await api('dead-scan/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})});const d=await r.json();if(!r.ok)throw Error(d.error||'Ошибка удаления');document.getElementById('manualDomainCount').textContent='Удалено каналов: '+d.deleted+' · резервная копия: '+d.backup;await load();await filterManualDomain()}
 catch(e){document.getElementById('manualDomainCount').textContent='Ошибка удаления: '+e.message}
};
setInterval(refreshDeadScan,1500);loadDeadSettings();refreshDeadScan();
loadIdcSettings();load();translatePage();
</script></body></html>"""

def read_options() -> dict:
    try:
        data = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
        options = data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        options = {}
    try:
        credentials = json.loads(CREDENTIALS_FILE.read_text(encoding="utf-8"))
        if isinstance(credentials, dict):
            options.update({key: credentials[key] for key in ("host", "login", "password") if key in credentials})
    except (OSError, json.JSONDecodeError):
        pass
    return options

def safe_www_path(value: str, default: str) -> Path:
    raw_value = str(value or default).strip()
    # HA accepts /homeassistant/www and /config/www paths; Docker uses paths
    # relative to the persistent /data/www directory.
    if raw_value.startswith("/config/www/"):
        raw_value = str(WWW_DIR / raw_value[len("/config/www/"):])
    elif raw_value.startswith("/homeassistant/www/") and HA_CONFIG_DIR != Path("/homeassistant"):
        raw_value = str(WWW_DIR / raw_value[len("/homeassistant/www/"):])
    raw = Path(raw_value)
    if raw.is_absolute():
        path = raw
    elif raw.parts and raw.parts[0] == "www":
        path = HA_CONFIG_DIR / raw
    else:
        path = WWW_DIR / raw
    resolved = path.resolve()
    root = WWW_DIR.resolve()
    if resolved == root or root not in resolved.parents:
        raise ValueError("Укажите файл внутри папки " + str(root) + ", например www/idc_template.m3u")
    return resolved

def paths() -> tuple[Path, Path]:
    opts = read_options()
    source_value = str(opts.get("source_playlist", "www/idc_template.m3u"))
    output_value = str(opts.get("output_playlist", "www/idc_tv.m3u"))
    # Migrate the previous defaults automatically; never write to the source file.
    if source_value == "/share/idc_source.m3u":
        source_value = "/homeassistant/www/idc_template.m3u"
    if output_value == "/share/idc_custom.m3u":
        output_value = "/homeassistant/www/idc_tv.m3u"
    source = safe_www_path(source_value, "www/idc_template.m3u")
    output = safe_www_path(output_value, "www/idc_tv.m3u")
    if source == output:
        raise ValueError("Исходный и выходной файлы должны быть разными")
    return source, output

def read_edits() -> dict:
    try:
        data = json.loads(EDITS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_channel_names():
    return read_name_file(CATALOG_FILE) | read_name_file(NAMES_FILE)

def read_name_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): str(v).strip() for k, v in data.items() if str(k).isdigit() and str(v).strip()} if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}

def write_name_file(path: Path, names: dict) -> int:
    clean = {str(k): str(v).strip() for k, v in names.items() if str(k).isdigit() and str(v).strip() and len(str(v)) <= 200}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return len(clean)

def write_channel_names(names):
    manual = read_name_file(NAMES_FILE)
    manual.update({str(k): str(v).strip() for k, v in names.items() if str(k).isdigit() and str(v).strip() and len(str(v)) <= 200})
    return write_name_file(NAMES_FILE, manual)


def read_custom_logos() -> dict:
    try:
        data = json.loads(CUSTOM_LOGOS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def write_custom_logos(data: dict) -> None:
    CUSTOM_LOGOS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CUSTOM_LOGOS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CUSTOM_LOGOS_FILE)


def logo_file_key(channel_id: str) -> str:
    return hashlib.sha256(channel_id.encode("utf-8")).hexdigest()


def custom_logo_url(request, filename: str) -> str:
    host = request.headers.get("Host", "")
    if not re.fullmatch(r"[A-Za-z0-9.:-]{1,255}", host):
        raise ValueError("Не удалось определить адрес Home Assistant для ссылки логотипа")
    proto = request.headers.get("X-Forwarded-Proto", "https").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        proto = "https"
    suffix = "/idc_logos/" + filename if STANDALONE else "/local/idc_logos/" + filename
    return proto + "://" + host + suffix


def image_payload(data_url: str) -> tuple[bytes, str]:
    match = re.fullmatch(r"data:image/(png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)", data_url or "")
    if not match:
        raise ValueError("Поддерживаются только PNG, JPG, WEBP и GIF")
    import base64
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except Exception:
        raise ValueError("Некорректные данные изображения")
    if not raw or len(raw) > 2 * 1024 * 1024:
        raise ValueError("Размер логотипа должен быть не больше 2 МБ")
    mime, ext = match.group(1), {"jpeg": "jpg"}.get(match.group(1), match.group(1))
    signatures = {
        "png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpeg": raw.startswith(b"\xff\xd8\xff"),
        "gif": raw.startswith((b"GIF87a", b"GIF89a")),
        "webp": len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP",
    }
    if not signatures[mime]:
        raise ValueError("Содержимое файла не соответствует формату изображения")
    return raw, ext


def fetch_idc_channel_names(host: str) -> int:
    """Load IDC's channel_list catalogue (groups[].channels[].id/name)."""
    status, _, body = http_text(f"https://{host}/api/json/channel_list", timeout=15)
    if status != 200:
        raise RuntimeError(f"IDC channel_list вернул HTTP {status}")
    data = json.loads(body)
    found = {}
    groups = data.get("groups", []) if isinstance(data, dict) else []
    for group in groups if isinstance(groups, list) else []:
        if not isinstance(group, dict):
            continue
        channels = group.get("channels", [])
        if not isinstance(channels, list):
            continue
        for channel in channels:
            if not isinstance(channel, dict):
                continue
            cid = str(channel.get("id", "")).strip()
            name = str(channel.get("name", "")).strip()
            if cid.isdigit() and name:
                found[cid] = name
    if not found:
        raise RuntimeError("IDC channel_list не содержит каналов с полями id/name")
    return write_name_file(CATALOG_FILE, found)

def http_text(url: str, timeout: int = 15) -> tuple[int, str, str]:
    req = urllib.request.Request(url, headers=SESSION_HEADERS)
    try:
        with SESSION_OPENER.open(req, timeout=timeout) as response:
            return response.status, response.geturl(), response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        return err.code, err.geturl(), err.read().decode("utf-8", errors="replace")

def idc_login_and_get_token() -> tuple[str, str]:
    opts = read_options()
    host = str(opts.get("host") or "iptvn.idc.md").strip().removeprefix("https://").removeprefix("http://").strip("/")
    login = str(opts.get("login") or "").strip()
    password = str(opts.get("password") or "")
    if not login or not password:
        raise RuntimeError("Укажите логин и пароль IDC в настройках аддона")
    query = urllib.parse.urlencode({"login": login, "pass": password, "settings": "all"})
    status, _, login_text = http_text(f"https://{host}/api/json/login?{query}")
    if status != 200:
        raise RuntimeError(f"IDC login вернул HTTP {status}")
    try:
        data = json.loads(login_text)
    except json.JSONDecodeError:
        data = {}
    sid = data.get("sid") or data.get("SSID") or data.get("token") if isinstance(data, dict) else None
    if not sid:
        match = re.search(r'"(?:sid|SSID|token)"\s*:\s*"([a-f0-9]{32})"', login_text, re.I)
        sid = match.group(1) if match else None
    if not sid:
        raise RuntimeError("IDC API не вернул токен сессии")
    try:
        count = fetch_idc_channel_names(host)
        LOG.info("IDC channel catalogue loaded: %s channel names", count)
    except Exception as err:
        LOG.warning("IDC channel catalogue is unavailable; saved/manual names will be used: %s", err)
    domains = re.findall(r"(iptv-[a-z0-9-]+\.idc\.md)", login_text, re.I)
    stream_domains = [d for d in domains if not d.lower().startswith("iptvn.")]
    domain = stream_domains[0] if stream_domains else "iptv-live.idc.md"
    query = urllib.parse.urlencode({"SSID": sid, "cid": "2"})
    status, _, url_text = http_text(f"https://{host}/api/json/get_url?{query}")
    if status != 200:
        raise RuntimeError(f"IDC get_url вернул HTTP {status}")
    match = re.search(r"ticket=([^&\"':+\s]+)", url_text)
    if not match:
        raise RuntimeError("В ответе IDC get_url не найден ticket")
    ticket = urllib.parse.quote(urllib.parse.unquote(match.group(1)), safe="")
    index_url = f"https://{domain}/hls/2/index.m3u8?ticket={ticket}"
    status, final_url, body = http_text(index_url)
    if status != 200:
        raise RuntimeError(f"Получение index.m3u8 вернуло HTTP {status}")
    match = re.search(r"[?&]ss=([a-f0-9]{32})", final_url + "\\n" + body, re.I)
    if not match:
        raise RuntimeError("Не удалось получить ss из index.m3u8")
    return match.group(1), domain

def idc_token_alive(domain: str, token: str) -> bool:
    url = f"https://{domain}/hls/2/live1.m3u8?ss={urllib.parse.quote(token, safe='')}"
    status, _, body = http_text(url, timeout=8)
    return status == 200 and "#EXTM3U" in body

def rewrite_stream_url(url: str, domain: str, token: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if not parsed.hostname or not parsed.hostname.lower().endswith(".idc.md"):
        return url
    if not re.fullmatch(r"/hls/[^/]+/(?:live1\.m3u8|index\.m3u8)", parsed.path):
        return url
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True) if k.lower() != "ss"]
    query.append(("ss", token))
    return urllib.parse.urlunsplit((parsed.scheme or "https", domain, parsed.path, urllib.parse.urlencode(query), parsed.fragment))

def rebuild_output() -> tuple[int, int]:
    header, channels, source, output = load_channels()
    with SESSION_LOCK:
        token, domain = SESSION["ss"], SESSION["domain"]
    exported, hidden = export_playlist(header, channels, output, domain if token else None, token)
    return exported, hidden

def session_worker():
    while True:
        opts = read_options()
        try:
            with SESSION_LOCK:
                token, domain = SESSION["ss"], SESSION["domain"]
            if token and domain and idc_token_alive(domain, token):
                with SESSION_LOCK:
                    SESSION["status"] = "Активна"
                    SESSION["last_ok"] = time.strftime("%Y-%m-%d %H:%M:%S")
                try:
                    rebuild_output()
                except Exception as err:
                    LOG.warning("IDC session is active, but playlist output was not refreshed: %s", err)
            else:
                new_token, new_domain = idc_login_and_get_token()
                if not idc_token_alive(new_domain, new_token):
                    raise RuntimeError("Новый токен IDC не прошёл проверку live1.m3u8")
                with SESSION_LOCK:
                    SESSION["ss"], SESSION["domain"] = new_token, new_domain
                    SESSION["status"] = "Активна, токен обновлён"
                    SESSION["last_ok"] = time.strftime("%Y-%m-%d %H:%M:%S")
                try:
                    rebuild_output()
                except Exception as err:
                    LOG.warning("IDC session is active, but playlist output was not refreshed: %s", err)
                LOG.info("IDC session active; stream domain %s", new_domain)
        except Exception as err:
            with SESSION_LOCK:
                SESSION["status"] = "Ошибка сессии: " + str(err)
            LOG.warning("IDC session maintenance failed: %s", err)
        try:
            delay = max(30, min(3600, int(opts.get("interval", 60))))
        except (TypeError, ValueError):
            delay = 60
        CREDENTIALS_CHANGED.wait(delay)
        CREDENTIALS_CHANGED.clear()

def read_dead_settings() -> dict:
    defaults = {"include_domains": [], "exclude_domains": [], "interval_hours": 0, "deletion_mode": "manual", "auto_delete_enabled": False, "auto_delete_after": 3, "auto_delete_auth_errors": False, "auto_delete_server_errors": False, "auto_delete_network_errors": False}
    try:
        data = json.loads(DEAD_SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            defaults.update(data)
    except (OSError, json.JSONDecodeError):
        pass
    return defaults

def clean_domain_list(value) -> list[str]:
    if isinstance(value, list):
        raw = value
    else:
        raw = re.split(r"[,;\s]+", str(value or ""))
    result = []
    for item in raw:
        host = str(item).strip().lower().rstrip(".")
        if not host:
            continue
        host = host.removeprefix("https://").removeprefix("http://").split("/")[0].split(":")[0]
        if not re.fullmatch(r"(?=.{1,253}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host) or ".." in host:
            raise ValueError("Некорректный домен: " + host)
        if host not in result:
            result.append(host)
    return result[:200]

def save_dead_settings(payload: dict) -> dict:
    include = clean_domain_list(payload.get("include_domains", []))
    exclude = clean_domain_list(payload.get("exclude_domains", []))
    try:
        interval = int(payload.get("interval_hours", 0))
    except (TypeError, ValueError):
        raise ValueError("Интервал должен быть числом часов")
    if interval < 0 or interval > 720:
        raise ValueError("Интервал должен быть от 0 до 720 часов")
    mode = str(payload.get("deletion_mode", "manual"))
    if mode not in ("manual", "auto"):
        raise ValueError("Неизвестный режим удаления")
    enabled = payload.get("auto_delete_enabled", False) is True
    try:
        delete_after = int(payload.get("auto_delete_after", 3))
    except (TypeError, ValueError):
        raise ValueError("Порог автоудаления должен быть 3, 4 или 5 сканирований")
    if delete_after not in (3, 4, 5):
        raise ValueError("Порог автоудаления должен быть 3, 4 или 5 сканирований")
    auth_errors = payload.get("auto_delete_auth_errors", False) is True
    server_errors = payload.get("auto_delete_server_errors", False) is True
    network_errors = payload.get("auto_delete_network_errors", False) is True
    settings = {"include_domains": include, "exclude_domains": exclude, "interval_hours": interval, "deletion_mode": mode, "auto_delete_enabled": enabled, "auto_delete_after": delete_after, "auto_delete_auth_errors": auth_errors, "auto_delete_server_errors": server_errors, "auto_delete_network_errors": network_errors}
    DEAD_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEAD_SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DEAD_SETTINGS_FILE)
    DEAD_SCHEDULER_CHANGED.set()
    return settings

def domain_matches(host: str, domains: list[str]) -> bool:
    return any(host == domain or host.endswith("." + domain) for domain in domains)

def dead_domain_allowed(url: str, settings: dict) -> bool:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    except Exception:
        host = ""
    include, exclude = settings.get("include_domains", []), settings.get("exclude_domains", [])
    if host and domain_matches(host, exclude):
        return False
    if include and (not host or not domain_matches(host, include)):
        return False
    return True

def delete_dead_channels(channel_ids: list[str]) -> dict:
    ids = {str(value) for value in channel_ids if str(value)}
    if not ids:
        raise ValueError("Не выбраны каналы для удаления")
    header, channels, source, output = load_channels()
    existing = {c["id"] for c in channels}
    ids &= existing
    if not ids:
        raise ValueError("Выбранные каналы больше не найдены в исходном плейлисте")
    backup = source.with_suffix(source.suffix + ".bak")
    shutil.copy2(source, backup)
    kept = [c for c in channels if c["id"] not in ids]
    lines = list(header) or ["#EXTM3U"]
    for channel in kept:
        lines.extend(channel["block"])
    tmp = source.with_suffix(source.suffix + ".tmp")
    tmp.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    tmp.replace(source)
    edits = read_edits()
    for channel_id in ids:
        edits.pop(channel_id, None)
    if isinstance(edits.get("__order__"), list):
        edits["__order__"] = [value for value in edits["__order__"] if value not in ids]
    EDITS_FILE.parent.mkdir(parents=True, exist_ok=True)
    EDITS_FILE.write_text(json.dumps(edits, ensure_ascii=False, indent=2), encoding="utf-8")
    rebuild_output()
    return {"deleted": len(ids), "backup": str(backup), "source": str(source), "output": str(output)}

def start_dead_scan() -> None:
    with DEAD_LOCK:
        if DEAD_STATE["running"]:
            raise ValueError("Проверка уже выполняется")
        DEAD_STOP.clear()
        DEAD_STATE.update({"running": True, "total": 0, "checked": 0, "skipped": 0, "deleted": 0, "results": [], "error": None, "started_at": time.strftime("%Y-%m-%d %H:%M:%S"), "finished_at": None})
    threading.Thread(target=dead_scan_worker, name="dead-link-scan", daemon=True).start()

def dead_scan_scheduler() -> None:
    while True:
        settings = read_dead_settings()
        interval = int(settings.get("interval_hours", 0) or 0)
        if interval <= 0:
            DEAD_SCHEDULER_CHANGED.wait(60)
            DEAD_SCHEDULER_CHANGED.clear()
            continue
        changed = DEAD_SCHEDULER_CHANGED.wait(interval * 3600)
        DEAD_SCHEDULER_CHANGED.clear()
        if changed:
            continue
        try:
            start_dead_scan()
        except Exception as err:
            LOG.info("Scheduled dead-link scan was not started: %s", err)

def probe_stream(url: str, timeout: int = 10) -> tuple[int | None, str]:
    """Probe a stream without downloading the full media: request only a tiny byte range."""
    if not url.startswith(("http://", "https://")):
        return None, "Некорректный URL"
    req = urllib.request.Request(url, headers={**SESSION_HEADERS, "Range": "bytes=0-2047", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            response.read(2048)
            code = response.status
            if code in (200, 206):
                return code, "Доступна"
            return code, "HTTP " + str(code)
    except urllib.error.HTTPError as err:
        try: err.read(512)
        except Exception: pass
        return err.code, ("Требуется авторизация" if err.code in (401, 403) else "HTTP " + str(err.code))
    except Exception as err:
        return None, "Ошибка соединения: " + str(err)[:180]

def dead_scan_worker() -> None:
    try:
        _, channels, _, _ = load_channels()
        settings = read_dead_settings()
        eligible, skipped = [], 0
        for channel in channels:
            if dead_domain_allowed(str(channel.get("url") or "").strip(), settings):
                eligible.append(channel)
            else:
                skipped += 1
        with DEAD_LOCK:
            DEAD_STATE["total"] = len(eligible)
            DEAD_STATE["skipped"] = skipped
        scan_results = []
        for channel in eligible:
            if DEAD_STOP.is_set():
                break
            url = str(channel.get("url") or "").strip()
            code, message = probe_stream(url) if url else (None, "URL отсутствует")
            ok = code in (200, 206)
            auth_failure = code in (401, 403) and settings.get("auto_delete_auth_errors") is True
            server_failure = code is not None and 500 <= code <= 599 and settings.get("auto_delete_server_errors") is True
            network_failure = code is None and message.startswith("Ошибка соединения:") and settings.get("auto_delete_network_errors") is True
            auto_deletable = (not url or code in (404, 410) or auth_failure or server_failure or network_failure)
            item = {"id": channel.get("id", ""), "title": channel.get("title", ""), "group": channel.get("group", ""), "url": url, "http": code, "status": message, "ok": ok, "auto_deletable": auto_deletable, "bad_scans": 0}
            scan_results.append(item)
            with DEAD_LOCK:
                DEAD_STATE["results"].append(item)
                DEAD_STATE["checked"] += 1
            DEAD_STOP.wait(0.25)
        # Update consecutive-failure counters only after a complete scan.
        if not DEAD_STOP.is_set():
            history = {}
            try:
                stored = json.loads(DEAD_HISTORY_FILE.read_text(encoding="utf-8"))
                if isinstance(stored, dict):
                    history = {str(k): int(v) for k, v in stored.items() if str(v).isdigit()}
            except (OSError, ValueError, json.JSONDecodeError):
                pass
            delete_ids = []
            threshold = int(settings.get("auto_delete_after", 3) or 3)
            for item in scan_results:
                channel_id = str(item.get("id") or "")
                if not channel_id:
                    continue
                if item["auto_deletable"]:
                    history[channel_id] = history.get(channel_id, 0) + 1
                else:
                    # A successful response or any non-definitive failure breaks the streak.
                    history.pop(channel_id, None)
                item["bad_scans"] = history.get(channel_id, 0)
                if settings.get("auto_delete_enabled") is True and item["auto_deletable"] and item["bad_scans"] >= threshold:
                    delete_ids.append(channel_id)
            DEAD_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
            history_tmp = DEAD_HISTORY_FILE.with_suffix(".tmp")
            history_tmp.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
            history_tmp.replace(DEAD_HISTORY_FILE)
            if delete_ids:
                deleted = delete_dead_channels(delete_ids)
                for channel_id in delete_ids:
                    history.pop(channel_id, None)
                history_tmp.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
                history_tmp.replace(DEAD_HISTORY_FILE)
                with DEAD_LOCK:
                    DEAD_STATE["deleted"] = deleted["deleted"]
                    DEAD_STATE["delete_backup"] = deleted["backup"]
            with DEAD_LOCK:
                DEAD_STATE["results"] = scan_results
    except Exception as err:
        with DEAD_LOCK:
            DEAD_STATE["error"] = str(err)
    finally:
        with DEAD_LOCK:
            DEAD_STATE["running"] = False
            DEAD_STATE["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")

def scan_worker(start: int, end: int, delay: float) -> None:
    try:
        _, existing, _, _ = load_channels()
        saved_names = read_channel_names()
        known = set()
        for channel in existing:
            match = re.search(r"/hls/(\d+)/live1\.m3u8", channel.get("url", ""))
            if match:
                known.add(int(match.group(1)))
        for cid in range(start, end + 1):
            if SCAN_STOP.is_set():
                break
            with SESSION_LOCK:
                token, domain = SESSION["ss"], SESSION["domain"]
            if not token or not domain:
                raise RuntimeError("Нет активной сессии IDC. Дождитесь авторизации и запустите сканирование снова.")
            url = "https://" + domain + "/hls/" + str(cid) + "/live1.m3u8?ss=" + urllib.parse.quote(token, safe="")
            if cid not in known:
                try:
                    status, final_url, body = http_text(url, timeout=7)
                    if status == 200 and "#EXTM3U" in body:
                        found_url = final_url if final_url.startswith("https://") else url
                        with SCAN_LOCK:
                            SCAN_STATE["found"].append({"cid": cid, "title": saved_names.get(str(cid), "IDC канал " + str(cid)), "logo": f"https://iptvn.idc.md/img/ico/png/{cid}_512.png", "tvg_id": str(cid), "url": found_url})
                except Exception as err:
                    LOG.debug("IDC scan channel %s failed: %s", cid, err)
            with SCAN_LOCK:
                SCAN_STATE["current"] = cid
                SCAN_STATE["checked"] += 1
            if delay and cid < end:
                SCAN_STOP.wait(delay)
    except Exception as err:
        with SCAN_LOCK:
            SCAN_STATE["error"] = str(err)
    finally:
        with SCAN_LOCK:
            SCAN_STATE["running"] = False
            SCAN_STATE["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")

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
        raise FileNotFoundError(f"Исходный M3U не найден: {path}. Положите свой файл в /homeassistant/www и проверьте настройку.")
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
        identity = parse_attr(extinf, "ha-id") or hashlib.sha1((tvg_id + "|" + url).encode("utf-8")).hexdigest()[:16]
        entries.append({
            "id": identity, "title": title, "description": parse_attr(extinf, "description"),
            "group": parse_attr(extinf, "group-title"), "logo": parse_attr(extinf, "tvg-logo"),
            "tvg_id": tvg_id, "hidden": False, "deleted": False, "url": url, "block": block,
            "url_index": url_index,
        })
    return header, entries

def load_channels() -> tuple[list[str], list[dict], Path, Path]:
    source, output = paths()
    header, entries = parse_playlist(source)
    edits = read_edits()
    custom_logos = read_custom_logos()
    for channel in entries:
        saved = edits.get(channel["id"], {})
        for key in ("title", "description", "group", "logo", "tvg_id", "hidden", "deleted"):
            if key in saved:
                channel[key] = saved[key]
        custom = custom_logos.get(channel["id"])
        if isinstance(custom, dict):
            channel["logo"] = custom.get("original_logo", "") if custom.get("deleted") else custom.get("url", channel["logo"])
    saved_order = edits.get("__order__", [])
    if isinstance(saved_order, list):
        rank = {cid: n for n, cid in enumerate(saved_order)}
        entries.sort(key=lambda channel: rank.get(channel["id"], len(rank)))
    return header, entries, source, output

def export_playlist(header: list[str], channels: list[dict], output: Path, domain: str | None = None, token: str | None = None) -> tuple[int, int]:
    visible = [c for c in channels if not c.get("hidden") and not c.get("deleted")]
    lines = list(header) or ["#EXTM3U"]
    for c in visible:
        block = list(c["block"])
        if domain and token:
            for line_no, line in enumerate(block):
                stripped_url = line.strip()
                if stripped_url.startswith(("http://", "https://")):
                    rewritten = rewrite_stream_url(stripped_url, domain, token)
                    if rewritten != stripped_url:
                        block[line_no] = rewritten + line[len(line.rstrip("\\r\\n")):]
        extinf = block[0].replace(' ha-id="' + str(c["id"]) + '"', "")
        extinf = set_attr(extinf, "tvg-id", str(c.get("tvg_id", ""))) if c.get("tvg_id") else re.sub(r'(?<!\S)tvg-id="[^"]*"\s*', "", extinf)
        extinf = set_attr(extinf, "tvg-logo", str(c.get("logo", ""))) if c.get("logo") else re.sub(r'(?<!\S)tvg-logo="[^"]*"\s*', "", extinf)
        extinf = set_attr(extinf, "group-title", str(c.get("group", ""))) if c.get("group") else re.sub(r'(?<!\S)group-title="[^"]*"\s*', "", extinf)
        extinf = set_attr(extinf, "description", str(c.get("description", ""))) if c.get("description") else re.sub(r'(?<!\S)description="[^"]*"\s*', "", extinf)
        extinf = set_attr(extinf, "tvg-name", str(c.get("title", ""))) if c.get("title") else extinf
        extinf = set_title(extinf, str(c.get("title", "")))
        block[0] = extinf
        lines.extend(block)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(output.suffix + ".tmp")
    tmp.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    tmp.replace(output)
    return len(visible), len(channels) - len(visible)



def make_stream_proxy_url(url: str) -> str:
    """Build a same-origin URL without exposing the IDC session token."""
    parsed = urllib.parse.urlsplit(url.strip())
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True) if k.lower() != "ss"]
    clean = urllib.parse.urlunsplit((parsed.scheme or "https", parsed.netloc, parsed.path, urllib.parse.urlencode(query), ""))
    encoded = base64.urlsafe_b64encode(clean.encode("utf-8")).decode("ascii").rstrip("=")
    return "?u=" + urllib.parse.quote(encoded, safe="")

def _is_idc_stream_url(url: str, active_domain: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()
        path = urllib.parse.unquote(parsed.path)
        return (
            parsed.scheme in ("http", "https")
            and bool(host)
            and not parsed.username
            and not parsed.password
            and (host == active_domain.lower() or host.endswith(".idc.md"))
            and bool(re.fullmatch(r"/hls/[0-9]+/[A-Za-z0-9._~!()*+,;=:@%/-]+", path))
            and not any(part in (".", "..") for part in path.split("/"))
        )
    except Exception:
        return False

def _valid_public_stream_url(url: str) -> bool:
    """Allow public HTTP(S) media hosts, but never local/private network targets."""
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").rstrip(".").lower()
        if parsed.scheme not in ("http", "https") or not host or parsed.username or parsed.password:
            return False
        if len(url) > 8192 or any(ord(ch) < 32 for ch in url):
            return False
        try:
            ip = ipaddress.ip_address(host)
            return ip.is_global
        except ValueError:
            if not re.fullmatch(r"[a-z0-9.-]+", host) or "." not in host:
                return False
        addresses = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(item[4][0]).is_global for item in addresses)
    except (OSError, ValueError):
        return False

def _valid_stream_url(url: str, active_domain: str) -> bool:
    return _is_idc_stream_url(url, active_domain) or _valid_public_stream_url(url)

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def _open_stream_upstream(url: str, headers: dict):
    opener = urllib.request.build_opener(_NoRedirect)
    current = url
    for _ in range(6):
        request = urllib.request.Request(current, headers=headers)
        try:
            response = opener.open(request, timeout=25)
        except urllib.error.HTTPError as err:
            if err.code not in (301, 302, 303, 307, 308):
                return err
            location = err.headers.get("Location")
            err.close()
            if not location:
                raise ValueError("Внешний сервер вернул перенаправление без адреса")
            next_url = urllib.parse.urljoin(current, location)
            if not _valid_public_stream_url(next_url) and not _is_idc_stream_url(next_url, SESSION.get("domain") or ""):
                raise ValueError("Перенаправление ведёт на недопустимый адрес")
            current = next_url
            continue
        return response
    raise ValueError("Слишком много перенаправлений потока")

def proxy_stream_request(handler, encoded_url: str) -> None:
    """Proxy IDC and public HLS media through the editor's same-origin endpoint."""
    try:
        if not encoded_url or len(encoded_url) > 8192:
            raise ValueError("Некорректный адрес потока")
        padded = encoded_url + "=" * (-len(encoded_url) % 4)
        target = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        with SESSION_LOCK:
            token, domain = SESSION.get("ss"), str(SESSION.get("domain") or "")
        is_idc = _is_idc_stream_url(target, domain)
        if not is_idc and not _valid_public_stream_url(target):
            handler.send_json(400, {"error": "Адрес внешнего потока недопустим или недоступен"})
            return
        parsed = urllib.parse.urlsplit(target)
        query = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True) if k.lower() != "ss"]
        if is_idc:
            if not token:
                handler.send_json(503, {"error": "Сессия IDC ещё не активна. Подождите авторизации."})
                return
            query.append(("ss", token))
        upstream_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query), ""))
        if is_idc:
            headers = dict(SESSION_HEADERS)
        else:
            headers = {"User-Agent": SESSION_HEADERS["User-Agent"], "Accept": handler.headers.get("Accept", "*/*")}
        range_header = handler.headers.get("Range")
        if range_header and re.fullmatch(r"bytes=\d*-\d*", range_header):
            headers["Range"] = range_header
        response = _open_stream_upstream(upstream_url, headers)
        with response:
            final_url = response.geturl()
            final_is_idc = _is_idc_stream_url(final_url, domain)
            if not final_is_idc and not _valid_public_stream_url(final_url):
                handler.send_json(502, {"error": "Сервер потока перенаправил запрос на недопустимый адрес"})
                return
            status = response.getcode()
            content_type = response.headers.get("Content-Type", "application/octet-stream")
            is_playlist = urllib.parse.urlsplit(final_url).path.lower().endswith(".m3u8") or "mpegurl" in content_type.lower()
            if is_playlist and status == 200:
                body = response.read(2 * 1024 * 1024 + 1)
                if len(body) > 2 * 1024 * 1024:
                    handler.send_json(502, {"error": "Плейлист превышает допустимый размер"})
                    return
                playlist = body.decode("utf-8-sig", errors="replace")
                def rewrite_uri(match):
                    absolute = urljoin(final_url, match.group(1))
                    if _valid_stream_url(absolute, domain):
                        return 'URI="' + make_stream_proxy_url(absolute) + '"'
                    return match.group(0)
                rewritten_lines = []
                for line in playlist.splitlines():
                    stripped = line.strip()
                    if not stripped:
                        rewritten_lines.append(line)
                    elif stripped.startswith("#"):
                        rewritten_lines.append(re.sub(r'URI="([^"]+)"', rewrite_uri, line, flags=re.I))
                    else:
                        absolute = urljoin(final_url, stripped)
                        rewritten_lines.append(make_stream_proxy_url(absolute) if _valid_stream_url(absolute, domain) else line)
                body = ("\n".join(rewritten_lines) + "\n").encode("utf-8")
                handler.send_response(200)
                handler.send_header("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8")
                handler.send_header("Content-Length", str(len(body)))
                handler.send_header("Cache-Control", "no-store")
                handler.send_header("Access-Control-Allow-Origin", "*")
                handler.end_headers()
                handler.wfile.write(body)
                return
            handler.send_response(status)
            for header_name in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                value = response.headers.get(header_name)
                if value:
                    handler.send_header(header_name, value)
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Access-Control-Allow-Origin", "*")
            handler.end_headers()
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                handler.wfile.write(chunk)
    except (ValueError, UnicodeError, OSError, urllib.error.URLError) as err:
        LOG.warning("HLS proxy request failed: %s", str(err)[:240])
        try:
            handler.send_json(502, {"error": "Не удалось получить поток: " + str(err)[:180]})
        except (BrokenPipeError, ConnectionResetError):
            pass
    except Exception:
        LOG.exception("Unexpected HLS proxy error")
        try:
            handler.send_json(502, {"error": "Внутренняя ошибка прокси потока"})
        except (BrokenPipeError, ConnectionResetError):
            pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        LOG.info("%s - %s", self.address_string(), fmt % args)

    def authorized(self) -> bool:
        if not HTTP_USER and not HTTP_PASSWORD:
            return True
        import base64
        expected = "Basic " + base64.b64encode((HTTP_USER + ":" + HTTP_PASSWORD).encode()).decode()
        if self.headers.get("Authorization", "") == expected:
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="IDC IPTV Editor"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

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
        # IPTV clients cannot reliably send HTTP Basic Auth. Keep the editor/API
        # protected, but allow read-only playlist and its custom logos publicly.
        public_playlist = path.endswith("/playlist.m3u")
        public_logo = re.search(r"/idc_logos/([a-f0-9]{64}\.(?:png|jpg|webp|gif))$", path)
        if not (public_playlist or public_logo) and not self.authorized():
            return
        if path.endswith("/api/stream") or path == "/api/stream":
            params = urllib.parse.parse_qs(urlparse(self.path).query)
            return proxy_stream_request(self, (params.get("u") or [""])[0])
        logo_match = public_logo
        if logo_match:
            target = CUSTOM_LOGOS_DIR / logo_match.group(1)
            try:
                raw = target.read_bytes()
                content_type = {".png":"image/png",".jpg":"image/jpeg",".webp":"image/webp",".gif":"image/gif"}[target.suffix]
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(raw)
            except OSError:
                return self.send_json(404, {"error": "Логотип не найден"})
            return
        if path.endswith("/logo.png") or path == "/logo.png":
            try:
                logo = Path(__file__).with_name("logo.png").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(logo)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(logo)
            except Exception as err:
                return self.send_json(404, {"error": "Логотип IDC недоступен: " + str(err)})
            return
        if path.endswith("/api/channels") or path == "/api/channels":
            try:
                header, channels, source, output = load_channels()
                public = [{k: c[k] for k in ("id", "title", "description", "group", "logo", "tvg_id", "url", "hidden", "deleted")} for c in channels]
                custom_logos = read_custom_logos()
                for item in public:
                    item["custom_logo"] = bool(isinstance(custom_logos.get(item["id"]), dict) and not custom_logos[item["id"]].get("deleted"))
                with SESSION_LOCK:
                    session_status = SESSION["status"]
                with SESSION_LOCK:
                    session_domain = SESSION["domain"]
                    token_active = bool(SESSION["ss"])
                    last_ok = SESSION["last_ok"]
                return self.send_json(200, {"channels": public, "source": str(source), "output": str(output), "session": session_status, "domain": session_domain, "token_active": token_active, "last_ok": last_ok})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/dead-scan/settings") or path == "/api/dead-scan/settings":
            return self.send_json(200, read_dead_settings())
        if path.endswith("/api/dead-scan") or path == "/api/dead-scan":
            with DEAD_LOCK:
                snapshot = dict(DEAD_STATE)
                snapshot["results"] = list(DEAD_STATE["results"])
            return self.send_json(200, snapshot)
        if path.endswith("/api/scan/names") or path == "/api/scan/names":
            return self.send_json(200, {"names": read_channel_names()})
        if path.endswith("/api/scan") or path == "/api/scan":
            with SCAN_LOCK:
                snapshot = dict(SCAN_STATE)
                snapshot["found"] = list(SCAN_STATE["found"])
            return self.send_json(200, snapshot)
        if path.endswith("/api/settings") or path == "/api/settings":
            opts = read_options()
            return self.send_json(200, {
                "host": str(opts.get("host") or "iptvn.idc.md"),
                "login": str(opts.get("login") or ""),
                "password_set": bool(opts.get("password")),
            })
        if path.endswith("/api/health") or path == "/api/health":
            return self.send_json(200, {"ok": True})
        if path.endswith("/playlist.m3u"):
            try:
                _, output = paths()
                raw = output.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "audio/x-mpegurl; charset=utf-8")
                self.send_header("Content-Disposition", 'inline; filename="idc_tv.m3u"')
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
        if not self.authorized():
            return
        path = urlparse(self.path).path.rstrip("/")
        if path.endswith("/api/settings") or path == "/api/settings":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 2 or length > 16384:
                    raise ValueError("Некорректный размер запроса")
                payload = json.loads(self.rfile.read(length) or b"{}")
                host = str(payload.get("host") or "iptvn.idc.md").strip()
                host = host.removeprefix("https://").removeprefix("http://").strip("/")
                login = str(payload.get("login") or "").strip()
                password = str(payload.get("password") or "")
                if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host) or ".." in host:
                    raise ValueError("Укажите корректный адрес сервера IDC")
                if not login or len(login) > 256 or len(password) > 1024:
                    raise ValueError("Проверьте логин и пароль IDC")
                options = read_options()
                credentials = {"host": host, "login": login}
                if password:
                    credentials["password"] = password
                elif options.get("password"):
                    credentials["password"] = options["password"]
                CREDENTIALS_FILE.parent.mkdir(parents=True, exist_ok=True)
                tmp = CREDENTIALS_FILE.with_suffix(".tmp")
                tmp.write_text(json.dumps(credentials, ensure_ascii=False, indent=2), encoding="utf-8")
                os.chmod(tmp, 0o600)
                tmp.replace(CREDENTIALS_FILE)
                with SESSION_LOCK:
                    SESSION["ss"] = None
                    SESSION["status"] = "Ожидание авторизации"
                CREDENTIALS_CHANGED.set()
                return self.send_json(200, {"ok": True, "password_set": bool(options.get("password"))})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/channel-logo/upload") or path == "/api/channel-logo/upload":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 2 or length > 3_000_000:
                    raise ValueError("Размер запроса превышает допустимый лимит")
                payload = json.loads(self.rfile.read(length) or b"{}")
                channel_id = str(payload.get("id") or "")
                if not channel_id or len(channel_id) > 256:
                    raise ValueError("Не указан корректный канал")
                raw, ext = image_payload(payload.get("data_url", ""))
                _, channels, _, _ = load_channels()
                channel = next((c for c in channels if c["id"] == channel_id), None)
                if channel is None:
                    raise ValueError("Канал не найден. Сначала обновите список.")
                key = logo_file_key(channel_id)
                filename = key + "." + ext
                CUSTOM_LOGOS_DIR.mkdir(parents=True, exist_ok=True)
                target = CUSTOM_LOGOS_DIR / filename
                tmp = target.with_suffix(target.suffix + ".tmp")
                tmp.write_bytes(raw)
                tmp.replace(target)
                logos = read_custom_logos()
                previous = logos.get(channel_id, {})
                original = previous.get("original_logo", channel.get("logo", "")) if isinstance(previous, dict) else channel.get("logo", "")
                logos[channel_id] = {"url": custom_logo_url(self, filename), "filename": filename, "original_logo": original, "deleted": False}
                write_custom_logos(logos)
                return self.send_json(200, {"ok": True, "logo": logos[channel_id]["url"]})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/channel-logo/delete") or path == "/api/channel-logo/delete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                channel_id = str(payload.get("id") or "")
                logos = read_custom_logos()
                item = logos.get(channel_id)
                if not isinstance(item, dict):
                    return self.send_json(200, {"ok": True})
                filename = str(item.get("filename", ""))
                if re.fullmatch(r"[a-f0-9]{64}\.(?:png|jpg|webp|gif)", filename):
                    (CUSTOM_LOGOS_DIR / filename).unlink(missing_ok=True)
                item["deleted"] = True
                write_custom_logos(logos)
                return self.send_json(200, {"ok": True, "logo": item.get("original_logo", "")})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/dead-scan/settings") or path == "/api/dead-scan/settings":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 2 or length > 16384:
                    raise ValueError("Некорректный размер запроса")
                payload = json.loads(self.rfile.read(length) or b"{}")
                settings = save_dead_settings(payload)
                return self.send_json(200, {"ok": True, **settings})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/dead-scan/start") or path == "/api/dead-scan/start":
            try:
                start_dead_scan()
                return self.send_json(202, {"ok": True})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/dead-scan/delete") or path == "/api/dead-scan/delete":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 2 or length > 65536:
                    raise ValueError("Некорректный размер запроса")
                payload = json.loads(self.rfile.read(length) or b"{}")
                ids = payload.get("ids", [])
                if not isinstance(ids, list) or len(ids) > 10000:
                    raise ValueError("Некорректный список каналов")
                deleted = delete_dead_channels(ids)
                with DEAD_LOCK:
                    DEAD_STATE["deleted"] = DEAD_STATE.get("deleted", 0) + deleted["deleted"]
                    DEAD_STATE["results"] = [x for x in DEAD_STATE["results"] if x.get("id") not in set(ids)]
                return self.send_json(200, deleted)
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/dead-scan/stop") or path == "/api/dead-scan/stop":
            DEAD_STOP.set()
            return self.send_json(200, {"ok": True})
        if path.endswith("/api/scan/start") or path == "/api/scan/start":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                start, end = int(payload.get("start", 1)), int(payload.get("end", 1000))
                delay = int(payload.get("delay", 300))
                if start < 1 or end < start or end > 10000 or end - start > 9999:
                    raise ValueError("Диапазон должен быть от 1 до 10000, максимум 10000 номеров")
                if delay < 100 or delay > 5000:
                    raise ValueError("Пауза должна быть от 100 до 5000 мс")
                with SCAN_LOCK:
                    if SCAN_STATE["running"]:
                        raise ValueError("Сканирование уже выполняется")
                    SCAN_STOP.clear()
                    SCAN_STATE.update({"running": True, "start": start, "end": end, "current": start, "checked": 0, "found": [], "error": None, "started_at": time.strftime("%Y-%m-%d %H:%M:%S"), "finished_at": None})
                threading.Thread(target=scan_worker, args=(start, end, delay / 1000), daemon=True).start()
                return self.send_json(202, {"ok": True})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/scan/names") or path == "/api/scan/names":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                names = payload.get("names", {})
                if not isinstance(names, dict):
                    raise ValueError("Ожидается словарь CID → название")
                return self.send_json(200, {"ok": True, "saved": write_channel_names(names)})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
        if path.endswith("/api/scan/stop") or path == "/api/scan/stop":
            SCAN_STOP.set()
            return self.send_json(200, {"ok": True})
        if path.endswith("/api/database/clear") or path == "/api/database/clear":
            try:
                with SCAN_LOCK:
                    if SCAN_STATE["running"]:
                        raise ValueError("Сначала остановите сканирование каналов")
                with DEAD_LOCK:
                    if DEAD_STATE["running"]:
                        raise ValueError("Сначала остановите проверку ссылок")
                # Очистка только вспомогательной базы редактора. Плейлисты,
                # учётные данные IDC и настройки пользователя не затрагиваются.
                for file_path in (EDITS_FILE, NAMES_FILE, CATALOG_FILE,
                                  CUSTOM_LOGOS_FILE, DEAD_HISTORY_FILE):
                    file_path.unlink(missing_ok=True)
                if CUSTOM_LOGOS_DIR.exists():
                    for logo_path in CUSTOM_LOGOS_DIR.iterdir():
                        if logo_path.is_file() and re.fullmatch(r"[a-f0-9]{64}\.(?:png|jpg|webp|gif)", logo_path.name):
                            logo_path.unlink(missing_ok=True)
                with DEAD_LOCK:
                    DEAD_STATE.update({"running": False, "total": 0, "checked": 0,
                                       "skipped": 0, "deleted": 0, "results": [],
                                       "error": None, "started_at": None, "finished_at": None})
                with SCAN_LOCK:
                    SCAN_STATE.update({"running": False, "start": 0, "end": 0,
                                       "current": 0, "checked": 0, "found": [],
                                       "error": None, "started_at": None, "finished_at": None})
                return self.send_json(200, {"ok": True})
            except Exception as err:
                return self.send_json(400, {"error": str(err)})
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
            old_by_id = {c["id"]: c for c in originals}
            edited, seen, deleted_count = [], set(), 0
            for item in incoming:
                if not isinstance(item, dict):
                    continue
                cid = str(item.get("id") or "")
                old = old_by_id.get(cid, {})
                is_new = bool(item.get("is_new")) or cid.startswith("new-")
                if not old and not is_new:
                    continue
                if cid in seen:
                    raise ValueError("Повторяется идентификатор канала")
                seen.add(cid)
                channel = dict(old)
                if is_new:
                    channel = {"id": uuid.uuid4().hex[:16], "block": ["#EXTINF:-1,Новый канал"], "url_index": None}
                for key in ("title", "description", "group", "logo", "tvg_id", "url"):
                    value = item.get(key, old.get(key, ""))
                    if not isinstance(value, str) or len(value) > 4000:
                        raise ValueError("Некорректное значение поля " + key)
                    channel[key] = value.strip() if key == "url" else value
                channel["hidden"] = bool(item.get("hidden", False))
                channel["deleted"] = bool(item.get("deleted", False))
                if channel["deleted"]:
                    deleted_count += 1
                    continue
                block = list(channel.get("block") or ["#EXTINF:-1,"])
                extinf = set_attr(block[0], "ha-id", channel["id"])
                for attr, key in (("tvg-id", "tvg_id"), ("tvg-logo", "logo"), ("group-title", "group"), ("description", "description")):
                    extinf = set_attr(extinf, attr, channel[key]) if channel[key] else re.sub(r'(?<!\S)' + re.escape(attr) + r'="[^"]*"\s*', "", extinf)
                extinf = set_attr(extinf, "tvg-name", channel["title"]) if channel["title"] else extinf
                block[0] = set_title(extinf, channel["title"])
                url_index = channel.get("url_index")
                if url_index is not None and url_index < len(block):
                    block[url_index] = channel["url"]
                elif channel["url"]:
                    block.append(channel["url"])
                channel["block"] = block
                edited.append(channel)
            new_edits = {c["id"]: {"hidden": True} for c in edited if c.get("hidden")}
            new_edits["__order__"] = [c["id"] for c in edited]
            source.parent.mkdir(parents=True, exist_ok=True)
            backup = source.with_suffix(source.suffix + ".bak")
            if source.exists():
                shutil.copy2(source, backup)
            source_lines = list(header) or ["#EXTM3U"]
            for channel in edited:
                source_lines.extend(channel["block"])
            tmp = source.with_suffix(source.suffix + ".tmp")
            tmp.write_text("\n".join(source_lines).rstrip() + "\n", encoding="utf-8")
            tmp.replace(source)
            EDITS_FILE.parent.mkdir(parents=True, exist_ok=True)
            EDITS_FILE.write_text(json.dumps(new_edits, ensure_ascii=False, indent=2), encoding="utf-8")
            logo_overrides = read_custom_logos()
            fresh_header, fresh_channels = parse_playlist(source)
            fresh_by_id = {c["id"]: c for c in fresh_channels}
            for logo_id, logo_data in list(logo_overrides.items()):
                saved_channel = fresh_by_id.get(logo_id)
                if (not isinstance(logo_data, dict) or logo_data.get("deleted")
                        or saved_channel is None or saved_channel.get("logo", "") != logo_data.get("url")):
                    filename = str(logo_data.get("filename", "")) if isinstance(logo_data, dict) else ""
                    if re.fullmatch(r"[a-f0-9]{64}\.(?:png|jpg|webp|gif)", filename):
                        (CUSTOM_LOGOS_DIR / filename).unlink(missing_ok=True)
                    logo_overrides.pop(logo_id, None)
            write_custom_logos(logo_overrides)
            for channel in fresh_channels:
                channel["hidden"] = bool(new_edits.get(channel["id"], {}).get("hidden", False))
            with SESSION_LOCK:
                active_token, active_domain = SESSION["ss"], SESSION["domain"]
            exported, hidden = export_playlist(fresh_header, fresh_channels, output, active_domain if active_token else None, active_token)
            return self.send_json(200, {"ok": True, "source": str(source), "backup": str(backup) if backup.exists() else "не создавалась (исходник отсутствовал)", "output": str(output), "exported": exported, "hidden": hidden, "deleted": deleted_count})
        except Exception as err:
            LOG.exception("Failed to apply playlist changes")
            return self.send_json(400, {"error": str(err)})

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WWW_DIR.mkdir(parents=True, exist_ok=True)
    CUSTOM_LOGOS_DIR.mkdir(parents=True, exist_ok=True)
    if STANDALONE and not HTTP_PASSWORD:
        LOG.warning("Standalone mode has no HTTP_PASSWORD; keep port 8098 bound to localhost or protect it with a reverse proxy")
    LOG.info("Starting IDC IPTV Editor on port %s; source/output directory %s", PORT, WWW_DIR)
    threading.Thread(target=session_worker, name="idc-session-maintenance", daemon=True).start()
    threading.Thread(target=dead_scan_scheduler, name="dead-link-scheduler", daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

if __name__ == "__main__":
    main()