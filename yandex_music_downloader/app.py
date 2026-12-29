import os
import json
import threading
import subprocess
import time
import logging
import tempfile
import shutil

from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_file, abort
from yandex_music import Client
from werkzeug.exceptions import HTTPException

app = Flask(__name__, template_folder="/templates")

# The frontend polls /api/status every second. Keep that routine traffic out of
# the add-on access log while preserving logs for all other requests.
class StatusPollingLogFilter(logging.Filter):
    def filter(self, record):
        return '"/api/status ' not in record.getMessage()

logging.getLogger("werkzeug").addFilter(StatusPollingLogFilter())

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
        "delete_unliked": False,
        "short_file_limit": "00.31"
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



def _normalise_tag(value):
    return " ".join(str(value or "").casefold().strip().split())

PLAYLIST_NAME = "MusicSync.m3u8"
AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".aac", ".ogg", ".wav"}


def remove_empty_directories(save_dir=None):
    """Remove empty subdirectories bottom-up, never removing the configured library root."""
    root = Path(save_dir or load_settings().get("save_dir", DEFAULT_SAVE_DIR)).resolve()
    if not root.is_dir():
        return 0
    removed = 0
    # Bottom-up traversal ensures a parent becomes empty after its child is removed.
    for current, dirs, _ in os.walk(root, topdown=False):
        current_path = Path(current)
        if current_path == root:
            continue
        try:
            current_path.rmdir()
            removed += 1
            add_log("Удалена пустая папка: " + str(current_path.relative_to(root)))
        except OSError:
            # Keep folders that contain any file, hidden item, or non-empty child directory.
            pass
    return removed


def rebuild_sync_playlist(save_dir=None):
    """Rebuild a portable M3U from audio files that currently exist."""
    root = Path(save_dir or load_settings().get("save_dir", DEFAULT_SAVE_DIR)).resolve()
    if not root.is_dir():
        return {"written": False, "tracks": 0, "reason": "media folder unavailable"}

    # Clean up empty album/artist folders, including folders emptied by external sync.
    remove_empty_directories(root)
    playlist = root / PLAYLIST_NAME
    entries = []
    try:
        from mutagen import File as MutagenFile
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
                continue
            if path.name.endswith(".tmp") or ".tmp" in path.name:
                continue
            try:
                rel = path.relative_to(root).as_posix()
                audio = MutagenFile(str(path), easy=True)
                tags = audio.tags if audio else None
                title = (tags.get("title", [""])[0] if tags else "") or path.stem
                artists = (tags.get("artist", []) or tags.get("albumartist", [])) if tags else []
                artist = ", ".join(str(x) for x in artists) if artists else ""
                display = (str(artist) + " - " + str(title)) if artist else str(title)
                display = display.replace("\r", " ").replace("\n", " ")
                duration = int(getattr(audio.info, "length", 0)) if audio and getattr(audio, "info", None) else -1
                entries.append((rel.casefold(), duration, display, rel))
            except Exception as e:
                app.logger.warning("Не удалось прочитать теги %s для M3U: %s", path, e)
                rel = path.relative_to(root).as_posix()
                entries.append((rel.casefold(), -1, path.stem, rel))

        entries.sort(key=lambda item: item[0])
        content = ["#EXTM3U"]
        for _, duration, display, rel in entries:
            content.append("#EXTINF:" + str(duration) + "," + display)
            content.append(rel)
        rendered = "\n".join(content) + "\n"
        # Avoid rewriting an unchanged playlist every 30 seconds; that would
        # cause unnecessary synchronization traffic on the phone.
        try:
            if playlist.is_file() and playlist.read_text(encoding="utf-8") == rendered:
                return {"written": True, "tracks": len(entries), "path": str(playlist), "changed": False}
        except OSError:
            pass
        temp = playlist.with_suffix(playlist.suffix + ".tmp")
        temp.write_text(rendered, encoding="utf-8")
        temp.replace(playlist)
        invalidate_files_cache()
        return {"written": True, "tracks": len(entries), "path": str(playlist), "changed": True}
    except Exception:
        app.logger.exception("Не удалось обновить синхронизируемый плейлист %s", playlist)
        return {"written": False, "tracks": 0, "reason": "playlist generation failed"}


def playlist_refresh_worker():
    """Pick up file additions/deletions made by Syncthing or another file manager."""
    while True:
        try:
            rebuild_sync_playlist()
        except Exception:
            app.logger.exception("Playlist refresh worker failed")
        time.sleep(30)



def remove_unliked_files(save_dir, liked_tracks):
    """Audit local tracks against Yandex likes without deleting uncertain matches."""
    from mutagen import File as MutagenFile

    liked_signatures = set()
    liked_titles = set()
    for track in liked_tracks:
        title = _normalise_tag(getattr(track, "title", ""))
        artists = getattr(track, "artists", None) or []
        artist_names = [_normalise_tag(getattr(item, "name", "")) for item in artists]
        artist_names = [name for name in artist_names if name]
        artist = _normalise_tag(", ".join(artist_names))
        if title:
            liked_titles.add(title)
        if title and artist:
            liked_signatures.add((title, artist))

    if not liked_signatures or not liked_titles:
        add_log("Проверка устаревших файлов отменена: список избранного пуст или неполный. Все локальные файлы сохранены.")
        return {"deleted": 0, "candidates": 0, "skipped": 0, "protected": True}

    root = Path(save_dir).resolve()
    audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wav"}
    candidates = 0
    skipped = 0
    kept_by_title = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in audio_exts:
            continue
        try:
            audio = MutagenFile(str(path), easy=True)
            tags = audio.tags if audio else None
            if not tags:
                skipped += 1
                add_log(f"Сохранён файл без читаемых тегов (нужна ручная проверка): {path.relative_to(root)}")
                continue
            title_values = tags.get("title", [])
            artist_values = tags.get("artist", []) or tags.get("albumartist", [])
            title = _normalise_tag(title_values[0] if title_values else "")
            artist = _normalise_tag(", ".join(str(value) for value in artist_values) if artist_values else "")
            if not title or not artist:
                skipped += 1
                add_log(f"Сохранён файл без названия или исполнителя (нужна ручная проверка): {path.relative_to(root)}")
                continue
            if (title, artist) in liked_signatures:
                continue
            if title in liked_titles:
                kept_by_title += 1
                add_log(f"Оставлен файл с совпадающим названием, но отличающимися тегами: {path.relative_to(root)}")
                continue
            candidates += 1
            add_log(f"КАНДИДАТ НА УДАЛЕНИЕ (не удалён; требуется проверка): {path.relative_to(root)}")
        except Exception as e:
            skipped += 1
            add_log(f"Файл сохранён: не удалось проверить {path.name}: {e}")

    add_log(
        f"Проверка устаревших файлов завершена: удалено 0; кандидатов на проверку {candidates}; "
        f"оставлено по совпадению названия при отличии тегов {kept_by_title}; "
        f"пропущено файлов без подходящих метаданных {skipped}. Автоматическое удаление отключено для защиты библиотеки."
    )
    playlist_result = rebuild_sync_playlist(root)
    invalidate_files_cache()
    return {"deleted": 0, "candidates": candidates, "skipped": skipped, "protected": False, "playlist": playlist_result}


def run_download_worker(mode, selected_tracks, settings):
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
        if mode == "playlist_mp3":
            # This mode only converts audio already present in the configured library.
            # Never download the playlist again: normal downloader modes are responsible
            # for fetching tracks into save_dir.
            output_dir = str(settings.get("playlist_mp3_dir", "/media/Realtek/YandexPlaylistMP3")).strip()
            if not output_dir:
                add_log("ОШИБКА: Укажите папку для MP3.")
                return
            output_root = Path(output_dir).expanduser().resolve()
            source_root = Path(save_dir).expanduser().resolve()
            if not source_root.is_dir():
                add_log(f"ОШИБКА: Папка с уже скачанной музыкой не найдена: {source_root}")
                return
            output_root.mkdir(parents=True, exist_ok=True)
            audio_exts = {".mp3", ".flac", ".m4a", ".aac", ".ogg", ".wav", ".opus"}
            sources = sorted(
                p for p in source_root.rglob("*")
                if p.is_file()
                and p.suffix.lower() in audio_exts
                and not p.name.endswith(".tmp")
                and not p.name.endswith(".tmp.mp3")
                and not p.resolve().is_relative_to(output_root)
            )
            from mutagen import File as MutagenFile
            state["progress"] = {"current": 0, "total": len(sources), "converted": 0, "existing": 0, "failed": 0}
            add_log(f"Повторная загрузка из Яндекс Музыки не выполняется. Найдено локальных аудиофайлов: {len(sources)}.")
            add_log(f"Конвертация уже скачанной музыки в MP3: {source_root} → {output_root}")
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError("ffmpeg не найден в контейнере.")
            for index, source in enumerate(sources, 1):
                if state["stop_requested"]:
                    add_log("Конвертация остановлена пользователем.")
                    break
                state["current_track"] = source.stem
                temp_target = None
                try:
                    audio = MutagenFile(str(source), easy=True)
                    tags = audio.tags if audio else None
                    artist_values = (tags.get("artist", []) or tags.get("albumartist", [])) if tags else []
                    title_values = tags.get("title", []) if tags else []
                    artist = str(artist_values[0]) if artist_values else ""
                    title = str(title_values[0]) if title_values else source.stem

                    def safe_name(value):
                        value = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in str(value))
                        return " ".join(value.split()).strip(" .")[:150] or "Без названия"

                    base_name = safe_name((artist + " - " if artist else "") + title)
                    target = output_root / (base_name + ".mp3")
                    if target.exists() and skip_existing:
                        state["progress"]["existing"] += 1
                        add_log(f"Пропуск существующего MP3: {target.name}")
                    else:
                        suffix = 2
                        while target.exists():
                            target = output_root / f"{base_name} ({suffix}).mp3"
                            suffix += 1
                        temp_target = output_root / (target.stem + ".tmp.mp3")
                        result = subprocess.run(
                            [ffmpeg, "-nostdin", "-y", "-v", "error", "-i", str(source),
                             "-map", "0:a:0", "-vn", "-codec:a", "libmp3lame", "-q:a", "2",
                             "-map_metadata", "0", "-id3v2_version", "3", str(temp_target)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=900
                        )
                        if result.returncode != 0 or not temp_target.is_file() or temp_target.stat().st_size == 0:
                            raise RuntimeError((result.stderr or "ffmpeg не создал MP3")[-800:])
                        temp_target.replace(target)
                        state["progress"]["converted"] += 1
                        add_log(f"✓ MP3: {target.name}")
                except Exception as e:
                    if temp_target:
                        temp_target.unlink(missing_ok=True)
                    state["progress"]["failed"] += 1
                    add_log(f"✗ Не удалось преобразовать {source.name}: {e}")
                finally:
                    state["progress"]["current"] = index
            add_log(f"Итог конвертации: создано {state['progress'].get('converted', 0)}, уже было {state['progress'].get('existing', 0)}, ошибок {state['progress'].get('failed', 0)}. Папка: {output_root}")
            invalidate_files_cache()
        elif mode in ("all_likes", "selected_likes", "full_sync", "playlist_sync"):
            tracks_to_download = selected_tracks
            full_liked_tracks = None
            playlist_sync_tracks = None
            if mode == "playlist_sync":
                uid = str(settings.get("sync_playlist_uid", "")).strip()
                kind = str(settings.get("sync_playlist_kind", "")).strip()
                if not uid or not kind:
                    raise RuntimeError("Сначала выберите плейлист для синхронизации и сохраните настройки.")
                add_log("Получение треков выбранного плейлиста…")
                playlist_client = Client(token).init()
                if kind == "likes":
                    add_log("Выбран специальный список «Мне нравится»; получаю актуальные лайки из API…")
                    playlist_items = playlist_client.users_likes_tracks() or []
                else:
                    playlist_obj = playlist_client.users_playlists(int(kind), user_id=int(uid))
                    playlist_items = getattr(playlist_obj, "tracks", None) or []
                playlist_ids = []
                for item in playlist_items:
                    tr = getattr(item, "track", None) or item
                    track_id = getattr(tr, "id", None)
                    album_id = getattr(tr, "album_id", None)
                    if track_id is not None:
                        item_id = str(track_id) + (":" + str(album_id) if album_id else "")
                        if item_id not in playlist_ids:
                            playlist_ids.append(item_id)
                if not playlist_ids:
                    raise RuntimeError("Выбранный список пуст или API не вернул треки. Локальные файлы сохранены.")
                playlist_sync_tracks = playlist_client.tracks(playlist_ids)
                requested_ids = {str(x).split(":", 1)[0] for x in playlist_ids}
                returned_ids = {str(t.id) for t in (playlist_sync_tracks or []) if getattr(t, "id", None) is not None}
                if returned_ids != requested_ids:
                    raise RuntimeError("Синхронизация отменена: API вернул неполные метаданные выбранного списка. Локальные файлы сохранены.")
                tracks_to_download = playlist_ids
                label = "«Мне нравится»" if kind == "likes" else "плейлист"
                add_log("Список " + label + " проверен: " + str(len(playlist_ids)) + " треков. Сверка по путям из метаданных, не по тегам файлов.")
            if mode in ("all_likes", "full_sync"):
                add_log("Получение полного списка «Мне нравится» из API...")
                client = Client(token).init()
                likes = client.users_likes_tracks() or []
                tracks_to_download = [
                    f"{t.id}:{t.album_id}" if t.album_id else str(t.id)
                    for t in likes if getattr(t, "id", None) is not None
                ]
                if mode == "full_sync":
                    liked_ids = [str(t.id) for t in likes if getattr(t, "id", None) is not None]
                    if not liked_ids:
                        raise RuntimeError("Полная синхронизация отменена: API вернул пустой список «Мне нравится»; локальные файлы сохранены.")
                    add_log(f"Проверка полноты списка перед полной синхронизацией: {len(liked_ids)} треков…")
                    full_liked_tracks = client.tracks(liked_ids)
                    returned_ids = {str(t.id) for t in (full_liked_tracks or []) if getattr(t, "id", None) is not None}
                    if len(full_liked_tracks or []) != len(liked_ids) or returned_ids != set(liked_ids):
                        raise RuntimeError(f"Полная синхронизация отменена: API вернул неполные метаданные ({len(returned_ids)} из {len(liked_ids)} треков); локальные файлы сохранены.")
                    add_log("Список «Мне нравится» подтверждён. Сначала проверю и скачаю недостающие треки; удаление будет после успешной загрузки.")
                elif delete_unliked:
                    add_log("Проверка локальной медиатеки: сначала проверю полноту списка избранного…")
                    try:
                        liked_ids = [str(t.id) for t in likes if getattr(t, "id", None) is not None]
                        full_liked_tracks = client.tracks(liked_ids) if liked_ids else []
                        returned_ids = {str(t.id) for t in (full_liked_tracks or []) if getattr(t, "id", None) is not None}
                        expected_ids = set(liked_ids)
                        if not expected_ids:
                            add_log("ОЧИСТКА ОТМЕНЕНА: API вернул пустой список «Мне нравится». Локальные файлы сохранены.")
                        elif len(full_liked_tracks or []) != len(liked_ids) or returned_ids != expected_ids:
                            add_log(f"ОЧИСТКА ОТМЕНЕНА: API вернул неполные метаданные ({len(returned_ids)} из {len(expected_ids)} уникальных треков). Локальные файлы сохранены.")
                        else:
                            remove_unliked_files(save_dir, full_liked_tracks)
                    except Exception as e:
                        add_log(f"ОШИБКА синхронизации удаления: список избранного не проверен; файлы не очищены. {e}")

            total = len(tracks_to_download)
            stats = {"downloaded": 0, "existing": 0, "failed": 0, "unavailable": 0}
            state["progress"] = {"current": 0, "total": total, **stats}
            add_log(f"Получен актуальный список избранного: {total} треков. Начинаю проверку и загрузку.")

            # One API client and batched metadata requests replace one Python subprocess per track.
            from ymd import core
            from pathlib import Path as _Path
            from ymd.core import LyricsFormat, CoreTrackQuality

            client = core.init_client(token=token, timeout=30, max_try_count=3, retry_delay=2)
            batch_size = 50
            covers_cache = {}
            for batch_start in range(0, total, batch_size):
                if state["stop_requested"]:
                    break
                batch_args = tracks_to_download[batch_start:batch_start + batch_size]
                try:
                    batch_tracks = client.tracks(batch_args)
                except Exception as e:
                    stats["failed"] += len(batch_args)
                    state["progress"].update(stats)
                    state["progress"]["current"] = min(batch_start + len(batch_args), total)
                    add_log(f"ОШИБКА пакета {batch_start + 1}–{batch_start + len(batch_args)}: не удалось получить метаданные; эти треки отмечены как ошибочные. {type(e).__name__}: {e!r}")
                    continue

                batch_tracks = batch_tracks or []
                returned_ids = {str(t.id) for t in batch_tracks if getattr(t, "id", None) is not None}
                requested_ids = {str(item).split(":", 1)[0] for item in batch_args}
                missing = requested_ids - returned_ids
                if missing:
                    stats["unavailable"] += len(missing)
                    add_log(f"Предупреждение: API не вернул {len(missing)} трек(ов) из пакета {batch_start + 1}–{min(batch_start + len(batch_args), total)}. Они не считаются скачанными.")

                for track in batch_tracks:
                    if state["stop_requested"]:
                        add_log("Загрузка остановлена пользователем.")
                        break
                    track_arg = f"{track.id}:{track.albums[0].id}" if getattr(track, "albums", None) else str(track.id)
                    state["current_track"] = str(getattr(track, "title", track_arg))
                    add_log(f"[пакет {batch_start + 1}–{min(batch_start + len(batch_args), total)} из {total}] Проверка: {state['current_track']}")
                    try:
                        base_path = _Path(save_dir) / core.prepare_base_path(_Path(path_pattern), track)
                        if skip_existing and any(_Path(str(base_path) + suffix).is_file() for suffix in core.AUDIO_FILE_SUFFIXES):
                            stats["existing"] += 1
                            add_log(f"Пропуск уже скачанного трека: {state['current_track']}")
                            continue
                        # The downloader writes a temporary file inside the album directory.
                        # Ensure that directory exists before creating the temporary file.
                        # Do not recreate the configured library root here: if the media mount
                        # disappeared, fail clearly instead of writing into an unintended location.
                        library_root = _Path(save_dir)
                        if not library_root.is_dir():
                            raise FileNotFoundError(
                                f"Папка медиатеки недоступна: {library_root}. Проверьте подключение хранилища."
                            )
                        base_path.parent.mkdir(parents=True, exist_ok=True)
                        downloadable = core.to_downloadable_track(track, CoreTrackQuality(int(quality)), base_path)
                        try:
                            core.download_track(
                                track_info=downloadable,
                                lyrics_format=LyricsFormat(lyrics_format),
                                embed_cover=embed_cover,
                                cover_resolution=400,
                                covers_cache=covers_cache,
                                compatibility_level=1,
                            )
                        except FileNotFoundError:
                            # A directory may have disappeared between path preparation and
                            # opening the temporary file. Recreate only the album subdirectory
                            # and retry once, provided the configured library root still exists.
                            if not library_root.is_dir():
                                raise FileNotFoundError(
                                    f"Хранилище {library_root} стало недоступно во время скачивания."
                                )
                            base_path.parent.mkdir(parents=True, exist_ok=True)
                            core.download_track(
                                track_info=downloadable,
                                lyrics_format=LyricsFormat(lyrics_format),
                                embed_cover=embed_cover,
                                cover_resolution=400,
                                covers_cache=covers_cache,
                                compatibility_level=1,
                            )
                        # Verify the downloaded audio against the duration supplied by Yandex.
                        # Some API responses can produce short preview files while the downloader
                        # otherwise reports success. Never keep such a file as a full track.
                        from mutagen import File as MutagenFile
                        output_path = _Path(downloadable.path)
                        expected_seconds = (
                            float(getattr(track, "duration_ms", 0) or 0) / 1000.0
                        )
                        audio_check = MutagenFile(str(output_path))
                        actual_seconds = (
                            float(audio_check.info.length)
                            if audio_check and getattr(audio_check, "info", None)
                            else 0.0
                        )
                        info = downloadable.download_info
                        codec_name = getattr(getattr(info, "file_format", None), "codec", None)
                        codec_name = getattr(codec_name, "name", str(codec_name or "unknown"))
                        bitrate = getattr(info, "bitrate", None)
                        add_log(
                            f"Проверка аудио: API quality={getattr(info, 'quality', 'unknown')}, "
                            f"codec={codec_name}, bitrate={bitrate}, "
                            f"длительность API={expected_seconds:.1f} с, файл={actual_seconds:.1f} с."
                        )
                        if (
                            expected_seconds >= 90
                            and actual_seconds > 0
                            and actual_seconds < expected_seconds * 0.75
                            and expected_seconds - actual_seconds > 20
                        ):
                            try:
                                output_path.unlink(missing_ok=True)
                            finally:
                                invalidate_files_cache()
                            raise RuntimeError(
                                f"Скачан короткий фрагмент вместо полной записи: "
                                f"{actual_seconds:.1f} с из ожидаемых {expected_seconds:.1f} с. "
                                f"Файл удалён; проверьте доступность полной версии трека в аккаунте Яндекс Музыки."
                            )
                        if actual_seconds <= 0:
                            output_path.unlink(missing_ok=True)
                            invalidate_files_cache()
                            raise RuntimeError(
                                "Не удалось прочитать длительность скачанного аудиофайла; "
                                "повреждённый файл удалён, загрузка не засчитана как успешная."
                            )
                        stats["downloaded"] += 1
                        invalidate_files_cache()
                        add_log(f"✓ Скачан: {state['current_track']} ({actual_seconds:.1f} с)")
                    except Exception as e:
                        stats["failed"] += 1
                        add_log(f"✗ Ошибка трека {track_arg}: {type(e).__name__}: {e!r}")
                    finally:
                        state["progress"]["downloaded"] = stats["downloaded"]
                        state["progress"]["existing"] = stats["existing"]
                        state["progress"]["failed"] = stats["failed"]
                        state["progress"]["unavailable"] = stats["unavailable"]
                        state["progress"]["current"] = min(batch_start + len(batch_args), total)

                state["progress"]["current"] = min(batch_start + len(batch_args), total)
                state["progress"].update(stats)

            if not state["stop_requested"]:
                add_log(f"Итог: новых скачано {stats['downloaded']}; уже были на диске {stats['existing']}; ошибки {stats['failed']}; API не вернул {stats['unavailable']}.")
                if mode == "playlist_sync":
                    if stats["failed"] or stats["unavailable"]:
                        add_log("Очистка отменена: часть треков плейлиста не удалось проверить или скачать. Локальные файлы сохранены.")
                    else:
                        expected_paths = set()
                        for playlist_track in playlist_sync_tracks or []:
                            base = Path(save_dir) / core.prepare_base_path(Path(path_pattern), playlist_track)
                            expected_paths.update(str(Path(str(base) + suffix).resolve()) for suffix in core.AUDIO_FILE_SUFFIXES)
                        root = Path(save_dir).resolve()
                        removed = 0
                        audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wav", ".opus"}
                        for local_file in root.rglob("*"):
                            if local_file.is_file() and local_file.suffix.lower() in audio_exts and str(local_file.resolve()) not in expected_paths:
                                local_file.unlink()
                                removed += 1
                                add_log("Удалён файл, отсутствующий в выбранном плейлисте: " + str(local_file.relative_to(root)))
                        invalidate_files_cache()
                        add_log("Синхронизация плейлиста завершена: скачано " + str(stats["downloaded"]) + ", уже было " + str(stats["existing"]) + ", удалено файлов вне плейлиста " + str(removed) + ".")
                elif mode == "full_sync":
                    if stats["failed"] or stats["unavailable"]:
                        add_log("Удаление устаревших файлов отменено: загрузка завершилась с ошибками. Локальная медиатека сохранена.")
                    else:
                        add_log("Загрузка проверена без ошибок. Удаляю локальные треки, которых больше нет в «Мне нравится»…")
                        cleanup = remove_unliked_files(save_dir, full_liked_tracks)
                        add_log(f"Полная синхронизация завершена: скачано {stats['downloaded']}, уже было {stats['existing']}, удалено файлов {cleanup.get('deleted', 0)}, кандидатов на проверку {cleanup.get('candidates', 0)}, пропущено файлов без тегов {cleanup.get('skipped', 0)}.")
                elif stats["failed"] or stats["unavailable"]:
                    add_log("Синхронизация завершена с предупреждениями: 100% означает, что очередь проверена, а не что каждый трек скачан.")
                else:
                    add_log("✓ Очередь проверена без ошибок.")
            else:
                add_log(f"Задача остановлена. Успешно скачано {stats['downloaded']}, уже существовало {stats['existing']}, ошибок {stats['failed']}.")

    except Exception as e:
        add_log(f"Критическая ошибка: {e}")
    finally:
        rebuild_sync_playlist(save_dir)
        state["is_running"] = False
        state["current_track"] = ""
        add_log("Задача завершена.")



def scheduled_sync_worker():
    """Run the selected playlist/likes full sync once per day at the configured local time."""
    last_started_date = None
    while True:
        try:
            settings = load_settings()
            now = datetime.now()
            scheduled_time = str(settings.get("schedule_time", "03:00"))
            enabled = settings.get("schedule_enabled", False) in (True, "true", "True", 1, "1")
            if enabled and now.strftime("%H:%M") == scheduled_time and last_started_date != now.date():
                kind = str(settings.get("sync_playlist_kind", "")).strip()
                uid = str(settings.get("sync_playlist_uid", "")).strip()
                if not kind or not uid:
                    last_started_date = now.date()
                    add_log("Автосинхронизация не запущена: сначала выберите плейлист или «Мне нравится» в разделе «Синхронизация» и сохраните настройки.")
                elif state["is_running"]:
                    last_started_date = now.date()
                    add_log("Автосинхронизация пропущена: загрузчик уже занят.")
                else:
                    last_started_date = now.date()
                    source_name = "«Мне нравится»" if kind == "likes" else f"плейлист {uid}"
                    add_log(f"Запуск ежедневной полной синхронизации: {source_name}.")
                    t = threading.Thread(
                        target=run_download_worker,
                        args=("playlist_sync", [], "", settings),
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


@app.route("/api/likes/count", methods=["GET"])
def api_likes_count():
    settings = load_settings()
    token = settings.get("token", "").strip()
    if not token:
        return jsonify({"error": "Сначала укажите и сохраните OAuth-токен в настройках."}), 400
    try:
        client = Client(token).init()
        likes = client.users_likes_tracks()
        return jsonify({"total": len(likes or []), "updated_at": datetime.now().isoformat(timespec="seconds")})
    except Exception as e:
        app.logger.exception("Failed to refresh Yandex Music likes count")
        return jsonify({"error": f"Не удалось обновить число лайков: {e}"}), 500


@app.route("/api/likes/remove", methods=["POST"])
def api_likes_remove():
    """Remove selected tracks from the authenticated user's Yandex Music likes."""
    settings = load_settings()
    token = settings.get("token", "").strip()
    if not token:
        return jsonify({"error": "Сначала укажите и сохраните OAuth-токен Яндекс Музыки."}), 400

    data = request.get_json(silent=True) or {}
    raw_tracks = data.get("tracks", [])
    if not isinstance(raw_tracks, list) or not raw_tracks:
        return jsonify({"error": "Не выбраны треки для удаления."}), 400
    if len(raw_tracks) > 500:
        return jsonify({"error": "За один запрос можно удалить не более 500 треков."}), 400

    try:
        from yandex_music import Client
        client = Client(token).init()
        likes = client.users_likes_tracks() or []
        liked_ids = {str(track.id) for track in likes if getattr(track, "id", None) is not None}

        selected = []
        seen_ids = set()
        for value in raw_tracks:
            # The UI may send "track_id:album_id", but the Yandex likes/remove
            # endpoint accepts track IDs, not TrackId model objects or album IDs.
            track_id = str(value).split(":", 1)[0].strip()
            if not track_id.isdigit() or track_id in seen_ids:
                continue
            # Only remove tracks that are still present in the account's current likes.
            if track_id in liked_ids:
                selected.append(track_id)
                seen_ids.add(track_id)

        if not selected:
            return jsonify({"removed": 0, "skipped": len(raw_tracks),
                            "message": "Выбранные треки уже отсутствуют в избранном или не удалось проверить их ID."})

        # yandex_music expects a list of plain track IDs for this endpoint.
        removed = 0
        for start in range(0, len(selected), 100):
            batch = selected[start:start + 100]
            client.users_likes_tracks_remove(batch)
            removed += len(batch)

        add_log(f"Из избранного Яндекс Музыки удалено треков: {removed}.")
        return jsonify({"removed": removed, "skipped": len(raw_tracks) - len(selected),
                        "message": f"Удалено из избранного: {removed}."})
    except Exception as e:
        app.logger.exception("Failed to remove selected Yandex Music likes")
        return jsonify({"error": f"Не удалось удалить треки из избранного: {e}"}), 500


@app.route("/api/likes", methods=["GET"])
def api_likes():
    settings = load_settings()
    token = settings.get("token", "").strip()
    if not token:
        return jsonify({"error": "Сначала укажите и сохраните OAuth-токен в настройках."}), 400
    try:
        client = Client(token).init()
        likes_short = client.users_likes_tracks()
        track_ids = [f"{t.id}:{t.album_id}" if t.album_id else str(t.id) for t in likes_short]
        full_tracks = client.tracks(track_ids)
        result = []
        for idx, tr in enumerate(full_tracks):
            artists = ", ".join([a.name for a in tr.artists]) if tr.artists else "Неизвестный исполнитель"
            album_id = tr.albums[0].id if tr.albums else None
            album_title = tr.albums[0].title if tr.albums else ""
            track_arg = f"{tr.id}:{album_id}" if album_id else str(tr.id)
            cover_uri = tr.albums[0].cover_uri if tr.albums and tr.albums[0].cover_uri else ""
            if cover_uri:
                cover_uri = cover_uri.replace("%%", "400x400")
                # Yandex Music may return protocol-relative image URLs (//avatars.yandex.net/...).
                # Return an explicit HTTPS URL so the browser does not request it from this app.
                if cover_uri.startswith("//"):
                    cover_uri = "https:" + cover_uri
                elif cover_uri.startswith(("avatars.yandex.net/", "music-avatars.music.yandex.net/", "music.yandex.net/")):
                    # Some API responses omit the scheme. Without https:// the browser
                    # treats the host as a path on this Flask app and requests /music-avatars...
                    cover_uri = "https://" + cover_uri
            result.append({
                "index": idx + 1,
                "track_arg": track_arg,
                "title": tr.title or "Без названия",
                "artists": artists,
                "album": album_title,
                "duration_ms": tr.duration_ms or 0,
                "cover": cover_uri
            })
        return jsonify({"tracks": result, "total": len(result)})
    except Exception as e:
        return jsonify({"error": f"Не удалось загрузить список лайков: {e}"}), 500


@app.route("/api/playlists", methods=["GET"])
def api_playlists():
    settings = load_settings()
    token = settings.get("token", "").strip()
    if not token:
        return jsonify({"error": "Сначала укажите и сохраните OAuth-токен Яндекс Музыки."}), 400
    try:
        client = Client(token).init()
        # «Мне нравится» is a separate Yandex Music collection, not a user playlist.
        likes = client.users_likes_tracks() or []
        result = [{
            "uid": "likes",
            "kind": "likes",
            "title": "Мне нравится",
            "track_count": len(likes),
        }]
        playlists = client.users_playlists_list() or []
        for playlist in playlists:
            uid = getattr(playlist, "uid", None)
            kind = getattr(playlist, "kind", None)
            if uid is None or kind is None:
                continue
            result.append({"uid": str(uid), "kind": str(kind), "title": str(getattr(playlist, "title", None) or ("Плейлист " + str(kind))), "track_count": int(getattr(playlist, "track_count", 0) or 0)})
        return jsonify({"playlists": result})
    except Exception as e:
        app.logger.exception("Не удалось получить плейлисты Яндекс Музыки")
        return jsonify({"error": "Не удалось получить плейлисты: " + str(e)}), 500

@app.route("/api/download", methods=["POST"])
def api_download():
    if state["is_running"]:
        return jsonify({"error": "Загрузка уже выполняется!"}), 409
    data = request.json or {}
    mode = data.get("mode", "all_likes")
    selected_tracks = data.get("tracks", [])
    settings = load_settings()

    t = threading.Thread(
        target=run_download_worker,
        args=(mode, selected_tracks, settings),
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
    """Return audio tracks for the UI plus independent counts for the whole folder."""
    settings = load_settings()
    save_dir = Path(settings.get("save_dir", "/media/YandexLiked"))
    if not save_dir.exists() or not save_dir.is_dir():
        return jsonify({
            "files": [], "total_size_mb": 0, "audio_size_mb": 0,
            "total_size_all_mb": 0, "total_objects": 0, "total_files": 0,
            "total_dirs": 0, "audio_count": 0, "other_files_count": 0
        })

    root_key = str(save_dir.resolve())
    now = time.monotonic()
    with _files_cache_lock:
        cache_valid = (
            _files_cache["files"] is not None
            and _files_cache["root"] == root_key
            and now - _files_cache["at"] < 5.0
            and all(key in _files_cache for key in (
                "total_bytes", "total_size_all_bytes", "total_objects",
                "total_files", "total_dirs", "other_files_count"
            ))
        )
        if cache_valid:
            files_list = [dict(item) for item in _files_cache["files"]]
            audio_bytes = _files_cache["total_bytes"]
            total_size_all_bytes = _files_cache["total_size_all_bytes"]
            total_objects = _files_cache["total_objects"]
            total_files = _files_cache["total_files"]
            total_dirs = _files_cache["total_dirs"]
            other_files_count = _files_cache["other_files_count"]
        else:
            files_list = []
            audio_bytes = 0
            total_size_all_bytes = 0
            total_objects = 0
            total_files = 0
            total_dirs = 0
            other_files_count = 0
            # Keep the UI track list limited to playable audio formats.
            audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wav"}
            for root, dirs, names in os.walk(save_dir):
                # Count directories as objects, but not the selected root folder itself.
                total_dirs += len(dirs)
                total_objects += len(dirs)
                for fname in names:
                    full_p = Path(root) / fname
                    try:
                        stat = full_p.stat()
                    except OSError:
                        continue
                    total_files += 1
                    total_objects += 1
                    total_size_all_bytes += stat.st_size
                    suffix = full_p.suffix.lower()
                    if suffix not in audio_exts:
                        other_files_count += 1
                        continue
                    rel_p = str(full_p.relative_to(save_dir))
                    size_b = stat.st_size
                    audio_bytes += size_b
                    files_list.append({
                        "path": rel_p,
                        "name": fname,
                        "size_mb": round(size_b / (1024 * 1024), 2),
                        "modified": int(stat.st_mtime),
                        "cover": "/api/files/cover?path=" + __import__("urllib.parse", fromlist=["quote"]).quote(rel_p)
                    })
            _files_cache.update({
                "at": now, "root": root_key,
                "files": [dict(item) for item in files_list],
                "total_bytes": audio_bytes,
                "total_size_all_bytes": total_size_all_bytes,
                "total_objects": total_objects,
                "total_files": total_files,
                "total_dirs": total_dirs,
                "other_files_count": other_files_count
            })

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
        "total_size_mb": round(audio_bytes / (1024 * 1024), 2),
        "audio_size_mb": round(audio_bytes / (1024 * 1024), 2),
        "total_size_all_mb": round(total_size_all_bytes / (1024 * 1024), 2),
        "total_objects": total_objects,
        "total_files": total_files,
        "total_dirs": total_dirs,
        "audio_count": len(files_list),
        "other_files_count": other_files_count
    })


@app.route("/api/files/delete-short", methods=["POST"])
def api_files_delete_short():
    """Delete audio files whose readable duration is at or below the configured limit."""
    settings = load_settings()
    save_dir = Path(settings.get("save_dir", "/media/YandexLiked")).resolve()
    raw_limit = str((request.json or {}).get("limit", settings.get("short_file_limit", "00.31"))).strip()
    try:
        # Accept MM:SS or MM.SS (for example 0:31 or 0.31); plain numbers mean seconds.
        if ":" in raw_limit or "." in raw_limit:
            separator = ":" if ":" in raw_limit else "."
            parts = raw_limit.split(separator)
            if len(parts) != 2 or not all(part.strip().isdigit() for part in parts):
                raise ValueError
            minutes, seconds = (int(part.strip()) for part in parts)
            if seconds >= 60:
                raise ValueError
            limit_seconds = minutes * 60 + seconds
        else:
            limit_seconds = float(raw_limit)
        if limit_seconds <= 0 or limit_seconds > 86400:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "Укажите длительность в формате 00.31 (минуты.секунды) или в секундах (например, 31)."}), 400

    if not save_dir.is_dir():
        return jsonify({"error": "Папка музыки не найдена: " + str(save_dir)}), 400

    audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wav"}
    deleted = 0
    skipped = 0
    deleted_paths = []
    for root, _, names in os.walk(save_dir):
        for name in names:
            target = Path(root) / name
            if target.suffix.lower() not in audio_exts:
                continue
            try:
                from mutagen import File as MutagenFile
                audio = MutagenFile(str(target))
                duration = float(audio.info.length) if audio and getattr(audio, "info", None) else None
                if duration is None:
                    skipped += 1
                    continue
                if duration <= limit_seconds:
                    target.unlink()
                    deleted += 1
                    deleted_paths.append(str(target.relative_to(save_dir)))
            except (OSError, ValueError, TypeError, AttributeError):
                skipped += 1

    if deleted:
        # Remove empty album folders left behind, without touching the library root.
        for rel in deleted_paths:
            parent = (save_dir / rel).parent
            while parent != save_dir and parent.exists():
                try:
                    parent.rmdir()
                    parent = parent.parent
                except OSError:
                    break
        invalidate_files_cache()
        playlist_result = rebuild_sync_playlist(save_dir)
    else:
        playlist_result = {"written": False, "tracks": 0}
    return jsonify({
        "status": "ok",
        "deleted": deleted,
        "skipped": skipped,
        "limit_seconds": limit_seconds,
        "playlist": playlist_result
    })


@app.route("/api/files/sync-likes", methods=["POST"])
def api_files_sync_likes():
    """Start a full sync: download missing liked tracks, then remove stale local tracks."""
    settings = load_settings()
    token = settings.get("token", "").strip()
    if not token:
        return jsonify({"error": "Сначала укажите и сохраните OAuth-токен Яндекс Музыки."}), 400
    save_dir = Path(settings.get("save_dir", "/media/YandexLiked")).resolve()
    if not save_dir.is_dir():
        return jsonify({"error": f"Папка медиатеки не найдена: {save_dir}"}), 400
    if state["is_running"]:
        return jsonify({"error": "Другая загрузка или синхронизация уже выполняется."}), 409
    thread = threading.Thread(
        target=run_download_worker,
        args=("full_sync", [], settings),
        daemon=True,
    )
    thread.start()
    return jsonify({"status": "started", "message": "Полная синхронизация запущена: сначала загрузка недостающих треков, затем удаление устаревших."})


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
        playlist_result = rebuild_sync_playlist(save_dir)
    else:
        playlist_result = {"written": False, "tracks": 0}
    return jsonify({"status": "ok", "deleted": deleted, "playlist": playlist_result})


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


_background_workers_lock = threading.Lock()
_background_workers_started = False

def start_background_workers():
    """Start add-on background jobs once in the serving worker process."""
    global _background_workers_started
    with _background_workers_lock:
        if _background_workers_started:
            return
        _background_workers_started = True
        threading.Thread(target=scheduled_sync_worker, daemon=True, name="daily-sync-scheduler").start()
        threading.Thread(target=playlist_refresh_worker, daemon=True, name="sync-playlist-refresh").start()
        threading.Thread(target=rebuild_sync_playlist, daemon=True, name="initial-sync-playlist-build").start()


if __name__ == "__main__":
    start_background_workers()
    app.run(host="0.0.0.0", port=8099, threaded=True)
