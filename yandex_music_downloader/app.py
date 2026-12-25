import os
import json
import threading
import subprocess
import time
import logging
import hashlib
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_file, abort
from yandex_music import Client
from werkzeug.exceptions import HTTPException

app = Flask(__name__, template_folder="/templates")


class StatusAccessLogFilter(logging.Filter):
    """Keep routine UI polling out of the add-on log, without hiding other requests."""
    def filter(self, record):
        message = record.getMessage()
        return not ('"GET /api/status ' in message or '"GET /api/status?' in message)


logging.getLogger("werkzeug").addFilter(StatusAccessLogFilter())

@app.errorhandler(Exception)
def handle_api_error(error):
    if request.path.startswith("/api/"):
        if isinstance(error, HTTPException):
            return jsonify({"error": error.description}), error.code
        app.logger.exception("API request failed: %s %s", request.method, request.path)
        return jsonify({"error": "Внутренняя ошибка сервера. Подробности доступны в журнале дополнения."}), 500
    if isinstance(error, HTTPException):
        return error
    app.logger.exception("Page request failed")
    return "Внутренняя ошибка сервера. Проверьте журнал дополнения.", 500


SETTINGS_FILE = "/data/ui_settings.json"
DEFAULT_TOKEN = os.environ.get("YMD_TOKEN", "").strip()
DEFAULT_SAVE_DIR = os.environ.get("YMD_SAVE_DIR", "/media/YandexLiked").strip()

state = {
    "is_running": False,
    "stop_requested": False,
    "logs": [],
    "progress": {"current": 0, "total": 0},
    "current_track": ""
}

# Cache the expensive recursive media-library scan briefly; invalidate after mutations.
_files_cache = {"at": 0.0, "root": None, "files": None, "total_bytes": 0}
_files_cache_lock = threading.Lock()

def invalidate_files_cache():
    with _files_cache_lock:
        _files_cache.update({"at": 0.0, "root": None, "files": None, "total_bytes": 0})


def load_settings():
    data = {
        "token": DEFAULT_TOKEN,
        "save_dir": DEFAULT_SAVE_DIR,
        "quality": "2",
        "embed_cover": True,
        "skip_existing": True,
        "path_pattern": "#album-artist/#album/#number - #title",
        "lyrics_format": "none",
        "schedule_enabled": False,
        "schedule_time": "03:00",
        "delete_unliked": False
    }
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                data.update({k: v for k, v in saved.items() if v != ""})
        except Exception:
            pass
    if DEFAULT_TOKEN and not data.get("token"):
        data["token"] = DEFAULT_TOKEN
    return data


def save_settings_to_disk(new_data):
    current = load_settings()
    current.update(new_data)
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, ensure_ascii=False, indent=2)
    return current


def add_log(msg):
    state["logs"].append(msg)
    if len(state["logs"]) > 300:
        state["logs"] = state["logs"][-300:]
    print(msg, flush=True)


LIKES_SNAPSHOT_FILE = "/data/likes_api_snapshot.json"


def fetch_fresh_likes(client, source):
    """Request the full current likes list from Yandex, never a revision-only response."""
    likes = client.users_likes_tracks(if_modified_since_revision=0)
    if likes is None:
        raise RuntimeError("API не вернул список «Мне нравится»; синхронизация отменена.")
    revision = getattr(likes, "revision", None)
    count = len(likes)
    add_log(
        f"Свежий запрос плейлиста «Мне нравится» [{source}]: "
        f"получено {count} треков, revision={revision if revision is not None else 'не указан'}."
    )
    return likes


def log_likes_snapshot(likes, source):
    """Persist a snapshot of liked track IDs to compare fresh API responses."""
    ids = [str(getattr(track, "id")) for track in (likes or []) if getattr(track, "id", None) is not None]
    unique_ids = set(ids)
    fingerprint = hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:16]
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    previous = None
    try:
        with open(LIKES_SNAPSHOT_FILE, "r", encoding="utf-8") as f:
            previous = json.load(f)
    except (OSError, ValueError):
        pass

    add_log(f"Диагностика API [{source}] {now}: получено {len(ids)} записей, уникальных ID {len(unique_ids)}, повторов {len(ids) - len(unique_ids)}, отпечаток списка {fingerprint}.")
    if previous and isinstance(previous.get("ids"), list):
        old_ids = set(str(value) for value in previous["ids"])
        add_log(
            f"Сравнение с предыдущим запросом ({previous.get('timestamp', 'время неизвестно')}): "
            f"было {len(previous['ids'])}, сейчас {len(ids)}; "
            f"добавлено ID {len(unique_ids - old_ids)}, исчезло ID {len(old_ids - unique_ids)}; "
            f"список {'не изменился' if previous.get('fingerprint') == fingerprint else 'изменился'}."
        )
    try:
        os.makedirs(os.path.dirname(LIKES_SNAPSHOT_FILE), exist_ok=True)
        with open(LIKES_SNAPSHOT_FILE, "w", encoding="utf-8") as f:
            json.dump({"timestamp": now, "ids": ids, "fingerprint": fingerprint, "count": len(ids)}, f, ensure_ascii=False)
    except OSError as e:
        add_log(f"Не удалось сохранить снимок диагностики избранного: {e}")



def _normalise_tag(value):
    return " ".join(str(value or "").casefold().strip().split())


def remove_unliked_files(save_dir, liked_tracks, liked_track_ids=None):
    """Delete audio files in the configured library that no longer match a liked track."""
    from mutagen import File as MutagenFile

    liked_signatures = set()
    for track in liked_tracks or []:
        title = _normalise_tag(getattr(track, "title", ""))
        artists = getattr(track, "artists", None) or []
        artist = _normalise_tag(", ".join(getattr(item, "name", "") for item in artists))
        if title and artist:
            liked_signatures.add((title, artist))

    liked_ids = {str(value).split(":", 1)[0] for value in (liked_track_ids or []) if value}
    for track in liked_tracks or []:
        track_id = getattr(track, "id", None)
        if track_id is not None:
            liked_ids.add(str(track_id))

    if not liked_signatures and not liked_ids:
        add_log("Удаление не выполнено: API не вернуло пригодные ID или метаданные избранного. Файлы сохранены.")
        return

    root = Path(save_dir).resolve()
    audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wav"}
    removed = 0
    kept_by_id = 0
    kept_by_tags = 0
    skipped = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in audio_exts:
            continue
        try:
            # Read raw tags first: source URLs may carry a stable Yandex track ID.
            raw_audio = MutagenFile(str(path))
            raw_tags = getattr(raw_audio, "tags", None) if raw_audio else None
            file_ids = set()
            if raw_tags:
                for tag_value in raw_tags.values():
                    values = tag_value if isinstance(tag_value, (list, tuple)) else [tag_value]
                    for item in values:
                        match = __import__("re").search(r"/track/([0-9]+)(?:[/?#]|$)", str(item))
                        if match:
                            file_ids.add(match.group(1))

            if file_ids:
                if file_ids & liked_ids:
                    kept_by_id += 1
                    continue
                # An explicit track ID that is not liked is stronger evidence than title tags.
                path.unlink()
                removed += 1
                for lyric_ext in (".lrc", ".txt"):
                    sidecar = path.with_suffix(lyric_ext)
                    if sidecar.is_file():
                        sidecar.unlink()
                add_log(f"Удалён трек по ID, которого больше нет в «Мне нравится»: {path.relative_to(root)}")
                continue

            # Legacy files without an embedded source ID fall back to title/artist tags.
            audio = MutagenFile(str(path), easy=True)
            tags = audio.tags if audio else None
            if not tags:
                skipped += 1
                continue
            title_values = tags.get("title", [])
            artist_values = tags.get("artist", []) or tags.get("albumartist", [])
            title = _normalise_tag(title_values[0] if title_values else "")
            artist = _normalise_tag(", ".join(artist_values) if artist_values else "")
            if not title or not artist:
                skipped += 1
                continue
            if (title, artist) in liked_signatures:
                kept_by_tags += 1
            else:
                path.unlink()
                removed += 1
                for lyric_ext in (".lrc", ".txt"):
                    sidecar = path.with_suffix(lyric_ext)
                    if sidecar.is_file():
                        sidecar.unlink()
                add_log(f"Удалён трек по тегам, которого больше нет в «Мне нравится»: {path.relative_to(root)}")
        except Exception as e:
            skipped += 1
            add_log(f"Не удалось проверить файл {path.name}: {e}")
    add_log(f"Очистка завершена: удалено аудиофайлов {removed}, оставлено по ID {kept_by_id}, оставлено по тегам {kept_by_tags}, пропущено файлов без подходящих метаданных {skipped}.")


def _existing_track_ids(save_dir):
    """Read Yandex track IDs from tags so existing files are detected even if path patterns changed."""
    from mutagen import File as MutagenFile

    found = set()
    audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wav"}
    root = Path(save_dir)
    if not root.exists():
        return found
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in audio_exts:
            continue
        try:
            audio = MutagenFile(str(path))
            tags = getattr(audio, "tags", None) if audio else None
            if not tags:
                continue
            # The downloader embeds the source URL in metadata (WOAF on ID3,
            # comment/source fields on other formats). Inspect tag values only.
            for value in tags.values():
                values = value if isinstance(value, (list, tuple)) else [value]
                for item in values:
                    text_value = str(item)
                    match = __import__("re").search(r"/track/([0-9]+)(?:[/?#]|$)", text_value)
                    if match:
                        found.add(match.group(1))
        except Exception:
            continue
    return found


def run_download_worker(mode, selected_tracks, custom_url, settings):
    state["is_running"] = True
    state["stop_requested"] = False
    state["logs"] = []
    state["progress"] = {"current": 0, "total": 0}
    state["current_track"] = "Подготовка…"
    add_log("Задача запущена. Подготавливаю загрузчик…")

    token = settings.get("token", "").strip()
    save_dir = settings.get("save_dir", "/media/YandexLiked").strip()
    quality = str(settings.get("quality", "2"))
    embed_cover = bool(settings.get("embed_cover", True))
    skip_existing = bool(settings.get("skip_existing", True))
    delete_unliked = bool(settings.get("delete_unliked", False))
    path_pattern = settings.get("path_pattern", "#album-artist/#album/#number - #title").strip()
    lyrics_format = settings.get("lyrics_format", "none").strip()

    if not token:
        add_log("ОШИБКА: Не задан OAuth-токен Яндекс Музыки!")
        state["is_running"] = False
        state["current_track"] = ""
        return

    os.makedirs(save_dir, exist_ok=True)

    base_cmd = [
        "yandex-music-downloader",
        "--token", token,
        "--quality", quality,
        "--dir", save_dir,
        "--path-pattern", path_pattern,
        "--lyrics-format", lyrics_format
    ]
    if embed_cover:
        base_cmd.append("--embed-cover")
    if skip_existing:
        base_cmd.append("--skip-existing")

    try:
        if mode == "url":
            if not custom_url:
                add_log("ОШИБКА: Не указана ссылка для скачивания.")
                return
            state["progress"] = {"current": 1, "total": 1}
            add_log(f"Запуск загрузки по ссылке: {custom_url}")
            state["current_track"] = "Загрузка по ссылке"
            cmd = base_cmd + ["--url", custom_url]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in proc.stdout:
                if state["stop_requested"]:
                    proc.terminate()
                    add_log("Отправлена команда остановки загрузчику.")
                    break
                if line.strip():
                    add_log(line.strip())
            code = proc.wait()
            if code == 0:
                add_log("✓ Загрузка по ссылке завершилась успешно.")
            else:
                add_log(f"✗ Загрузчик завершился с кодом {code}. Проверьте сообщения выше.")

        elif mode in ("all_likes", "selected_likes"):
            tracks_to_download = selected_tracks
            if mode == "all_likes":
                add_log("Получение полного списка «Мне нравится» из API...")
                client = Client(token).init()
                likes = fetch_fresh_likes(client, "полная синхронизация")
                log_likes_snapshot(likes, "полная синхронизация")
                add_log(f"Яндекс Музыка вернула треков в «Мне нравится»: {len(likes or [])}.")
                if delete_unliked and not likes:
                    add_log("ОЧИСТКА ОТМЕНЕНА: свежий API-список пуст. Локальные файлы сохранены для защиты от случайного удаления.")
                elif delete_unliked:
                    add_log("Проверка локальной медиатеки: удалять файлы, отсутствующие в избранном…")
                    try:
                        # Include album IDs, matching the format used by the likes UI and download queue.
                        cleanup_track_ids = [
                            f"{t.id}:{t.album_id}" if getattr(t, "album_id", None) else str(t.id)
                            for t in (likes or [])
                        ]
                        full_liked_tracks = client.tracks(cleanup_track_ids) if cleanup_track_ids else []
                        add_log(f"Получены метаданные для очистки: {len(full_liked_tracks or [])} из {len(cleanup_track_ids)} треков.")
                        remove_unliked_files(save_dir, full_liked_tracks or [], cleanup_track_ids)
                    except Exception as e:
                        add_log(f"ОШИБКА синхронизации удаления: список избранного не проверен; файлы не очищены. {e}")
                tracks_to_download = [
                    f"{t.id}:{t.album_id}" if t.album_id else str(t.id)
                    for t in likes
                ]

            total = len(tracks_to_download)
            state["progress"] = {"current": 0, "total": total}
            add_log(f"Всего треков в очереди: {total}")

            # One API client and batched metadata requests replace one Python subprocess per track.
            from ymd import core
            from pathlib import Path as _Path
            from ymd.core import LyricsFormat, CoreTrackQuality

            client = core.init_client(token=token, timeout=30, max_try_count=3, retry_delay=2)
            batch_size = 50
            covers_cache = {}
            existing_track_ids = _existing_track_ids(save_dir) if skip_existing else set()
            if skip_existing:
                add_log(f"Проверка уже загруженных треков по тегам: найдено {len(existing_track_ids)} ID.")
            for batch_start in range(0, total, batch_size):
                if state["stop_requested"]:
                    break
                batch_args = tracks_to_download[batch_start:batch_start + batch_size]
                try:
                    batch_tracks = client.tracks(batch_args)
                except Exception as e:
                    add_log(f"Не удалось получить метаданные пакета {batch_start + 1}–{batch_start + len(batch_args)}: {e}")
                    continue

                # API can omit unavailable tracks; process the returned tracks in their response order.
                for track_offset, track in enumerate(batch_tracks or []):
                    if state["stop_requested"]:

                        add_log("Загрузка остановлена пользователем.")
                        break
                    idx = batch_start + track_offset + 1
                    state["progress"]["current"] = min(idx, total)
                    track_arg = f"{track.id}:{track.albums[0].id}" if getattr(track, "albums", None) else str(track.id)
                    state["current_track"] = str(getattr(track, "title", track_arg))
                    add_log(f"[пакет {batch_start + 1}–{min(batch_start + len(batch_args), total)} из {total}] Подготовка: {state['current_track']}")
                    try:
                        base_path = _Path(save_dir) / core.prepare_base_path(_Path(path_pattern), track)
                        if skip_existing and (
                            str(track.id) in existing_track_ids
                            or any(_Path(str(base_path) + suffix).is_file() for suffix in core.AUDIO_FILE_SUFFIXES)
                        ):
                            add_log(f"Пропуск уже скачанного трека: {state['current_track']}")
                            continue
                        # The downloader writes its temporary file inside the target directory.
                        # Create artist/album folders first, especially on mounted network shares.
                        base_path.parent.mkdir(parents=True, exist_ok=True)
                        downloadable = core.to_downloadable_track(track, CoreTrackQuality(int(quality)), base_path)
                        core.download_track(
                            track_info=downloadable,
                            lyrics_format=LyricsFormat(lyrics_format),
                            embed_cover=embed_cover,
                            cover_resolution=400,
                            covers_cache=covers_cache,
                            compatibility_level=1,
                        )
                        invalidate_files_cache()
                        existing_track_ids.add(str(track.id))
                        add_log(f"✓ Скачан: {state['current_track']}")
                    except Exception as e:
                        add_log(f"✗ Ошибка трека {track_arg}: {e}")
                state["progress"]["current"] = min(batch_start + len(batch_args), total)

            if not state["stop_requested"]:
                add_log("✓ Очередь обработана. Проверьте раздел «Скачанные файлы» для подтверждения результата.")
            else:
                add_log("Задача остановлена. Часть треков могла успеть скачаться.")

    except Exception as e:
        add_log(f"Критическая ошибка: {e}")
    finally:
        state["is_running"] = False
        state["current_track"] = ""
        add_log("Задача завершена.")



def scheduled_sync_worker():
    """Start one automatic likes sync per day at the configured local time."""
    last_started_date = None
    while True:
        try:
            settings = load_settings()
            now = datetime.now()
            scheduled_time = str(settings.get("schedule_time", "03:00"))
            enabled = settings.get("schedule_enabled", False) in (True, "true", "True", 1, "1")
            if enabled and now.strftime("%H:%M") == scheduled_time and last_started_date != now.date():
                last_started_date = now.date()
                if state["is_running"]:
                    add_log("Автосинхронизация пропущена: загрузчик уже занят.")
                else:
                    add_log("Запуск ежедневной автосинхронизации «Мне нравится».")
                    t = threading.Thread(
                        target=run_download_worker,
                        args=("all_likes", [], "", settings),
                        daemon=True
                    )
                    t.start()
        except Exception as e:
            app.logger.exception("Scheduled sync check failed: %s", e)
        time.sleep(20)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "POST":
        data = request.json or {}
        updated = save_settings_to_disk(data)
        return jsonify({"status": "ok", "settings": updated})
    return jsonify(load_settings())


@app.route("/api/likes", methods=["GET"])
def api_likes():
    settings = load_settings()
    token = settings.get("token", "").strip()
    if not token:
        return jsonify({"error": "Сначала укажите и сохраните OAuth-токен в настройках."}), 400
    try:
        client = Client(token).init()
        likes_short = fetch_fresh_likes(client, "обновление списка в интерфейсе")
        log_likes_snapshot(likes_short, "обновление списка в интерфейсе")
        track_ids = [f"{t.id}:{t.album_id}" if t.album_id else str(t.id) for t in likes_short]
        full_tracks = client.tracks(track_ids)
        result = []
        for idx, tr in enumerate(full_tracks):
            artists = ", ".join([a.name for a in tr.artists]) if tr.artists else "Неизвестный исполнитель"
            album_id = tr.albums[0].id if tr.albums else None
            album_title = tr.albums[0].title if tr.albums else ""
            track_arg = f"{tr.id}:{album_id}" if album_id else str(tr.id)
            result.append({
                "index": idx + 1,
                "track_arg": track_arg,
                "title": tr.title or "Без названия",
                "artists": artists,
                "album": album_title,
                "duration_ms": tr.duration_ms or 0,
                "cover": (tr.albums[0].cover_uri.replace("%%", "400x400") if tr.albums and tr.albums[0].cover_uri else "")
            })
        return jsonify({"tracks": result, "total": len(result)})
    except Exception as e:
        return jsonify({"error": f"Не удалось загрузить список лайков: {e}"}), 500


@app.route("/api/download", methods=["POST"])
def api_download():
    if state["is_running"]:
        return jsonify({"error": "Загрузка уже выполняется!"}), 409
    data = request.json or {}
    mode = data.get("mode", "all_likes")
    selected_tracks = data.get("tracks", [])
    custom_url = str(data.get("url", "")).strip()
    settings = load_settings()

    t = threading.Thread(
        target=run_download_worker,
        args=(mode, selected_tracks, custom_url, settings),
        daemon=True
    )
    t.start()
    return jsonify({"status": "started"})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    if state["is_running"]:
        state["stop_requested"] = True
        add_log("Запрос на остановку загрузки...")
    return jsonify({"status": "stopping"})


@app.route("/api/status", methods=["GET"])
def api_status():
    return jsonify(state)


@app.route("/api/files", methods=["GET"])
def api_files():
    settings = load_settings()
    save_dir = Path(settings.get("save_dir", "/media/YandexLiked"))
    if not save_dir.exists():
        return jsonify({"files": [], "total_size_mb": 0})

    root_key = str(save_dir.resolve())
    now = time.monotonic()
    with _files_cache_lock:
        cache_valid = (
            _files_cache["files"] is not None
            and _files_cache["root"] == root_key
            and now - _files_cache["at"] < 5.0
        )
        if cache_valid:
            files_list = [dict(item) for item in _files_cache["files"]]
            total_bytes = _files_cache["total_bytes"]
        else:
            files_list = []
            total_bytes = 0
            audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wav", ".lrc"}
            for root, _, files in os.walk(save_dir):
                for fname in files:
                    if os.path.splitext(fname)[1].lower() not in audio_exts:
                        continue
                    full_p = Path(root) / fname
                    try:
                        stat = full_p.stat()
                    except OSError:
                        continue
                    rel_p = str(full_p.relative_to(save_dir))
                    size_b = stat.st_size
                    total_bytes += size_b
                    files_list.append({
                        "path": rel_p,
                        "name": fname,
                        "size_mb": round(size_b / (1024 * 1024), 2),
                        "modified": int(stat.st_mtime),
                        "cover": "/api/files/cover?path=" + __import__("urllib.parse", fromlist=["quote"]).quote(rel_p)
                    })
            _files_cache.update({"at": now, "root": root_key, "files": [dict(item) for item in files_list], "total_bytes": total_bytes})

    sort = request.args.get("sort", "name")
    if sort == "newest":
        files_list.sort(key=lambda x: x["modified"], reverse=True)
    elif sort == "largest":
        files_list.sort(key=lambda x: x["size_mb"], reverse=True)
    elif sort == "artist":
        files_list.sort(key=lambda x: x["path"].casefold())
    else:
        files_list.sort(key=lambda x: x["name"].casefold())
    return jsonify({
        "files": files_list,
        "total_size_mb": round(total_bytes / (1024 * 1024), 2)
    })


@app.route("/api/files/delete", methods=["POST"])
def api_files_delete():
    settings = load_settings()
    save_dir = Path(settings.get("save_dir", "/media/YandexLiked")).resolve()
    paths = (request.json or {}).get("paths", [])
    deleted = 0

    for rel in paths:
        target = (save_dir / rel).resolve()
        if target.is_relative_to(save_dir) and target.is_file():
            target.unlink()
            deleted += 1
            parent = target.parent
            while parent != save_dir and parent.exists():
                try:
                    parent.rmdir()
                    parent = parent.parent
                except OSError:
                    break

    if deleted:
        invalidate_files_cache()
    return jsonify({"status": "ok", "deleted": deleted})


@app.route("/api/files/cover", methods=["GET"])
def api_files_cover():
    settings = load_settings()
    save_dir = Path(settings.get("save_dir", "/media/YandexLiked")).resolve()
    target = (save_dir / request.args.get("path", "")).resolve()
    if not target.is_file() or not target.is_relative_to(save_dir):
        abort(404)
    try:
        from mutagen import File as MutagenFile
        from flask import Response
        audio = MutagenFile(str(target))
        if audio and getattr(audio, "tags", None):
            for tag in audio.tags.values():
                if getattr(tag, "FrameID", "") == "APIC" and getattr(tag, "data", None):
                    return Response(tag.data, mimetype=getattr(tag, "mime", "image/jpeg"))
            covr = audio.tags.get("covr")
            if covr:
                return Response(bytes(covr[0]), mimetype="image/jpeg")
        if audio and getattr(audio, "pictures", None):
            return Response(audio.pictures[0].data, mimetype=audio.pictures[0].mime or "image/jpeg")
    except Exception as e:
        app.logger.debug("Cover read failed: %s", e)
    abort(404)


@app.route("/api/files/stream", methods=["GET"])
def api_files_stream():
    settings = load_settings()
    save_dir = Path(settings.get("save_dir", "/media/YandexLiked")).resolve()
    rel = request.args.get("path", "")
    target = (save_dir / rel).resolve()
    if target.is_relative_to(save_dir) and target.is_file():
        return send_file(target)
    return "Not found", 404


if __name__ == "__main__":
    threading.Thread(target=scheduled_sync_worker, daemon=True, name="daily-sync-scheduler").start()
    app.run(host="0.0.0.0", port=8099, threaded=True)
