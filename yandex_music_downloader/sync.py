import os
import subprocess
import sys
from yandex_music import Client

TOKEN = os.environ.get("YMD_TOKEN", "").strip()
SAVE_DIR = os.environ.get("YMD_SAVE_DIR", "/media/YandexLiked").strip()
QUALITY = os.environ.get("YMD_QUALITY", "2").strip()
EMBED_COVER = os.environ.get("YMD_EMBED_COVER", "true").lower() == "true"
SKIP_EXISTING = os.environ.get("YMD_SKIP_EXISTING", "true").lower() == "true"
PATH_PATTERN = os.environ.get("YMD_PATH_PATTERN", "#album-artist/#album/#number - #title").strip()
LYRICS_FORMAT = os.environ.get("YMD_LYRICS_FORMAT", "none").strip()


def main():
    if not TOKEN:
        print("ОШИБКА: Не указан токен Яндекс Музыки в настройках дополнения!", flush=True)
        sys.exit(1)

    os.makedirs(SAVE_DIR, exist_ok=True)
    print("Подключение к API Яндекс Музыки...", flush=True)

    try:
        client = Client(TOKEN).init()
        account_login = getattr(client.me.account, "login", "unknown")
        print(f"Успешная авторизация под аккаунтом: {account_login}", flush=True)
    except Exception as e:
        print(f"ОШИБКА авторизации: {e}", flush=True)
        sys.exit(1)

    likes = client.users_likes_tracks()
    total = len(likes)
    print(f"Найдено избранных треков: {total}. Папка сохранения: {SAVE_DIR}", flush=True)

    for i, t in enumerate(likes, 1):
        track_arg = f"{t.id}:{t.album_id}" if t.album_id else str(t.id)
        print(f"[{i}/{total}] Обработка трека: {track_arg}", flush=True)

        cmd = [
            "yandex-music-downloader",
            "--token", TOKEN,
            "--quality", QUALITY,
            "--track-id", track_arg,
            "--dir", SAVE_DIR,
            "--path-pattern", PATH_PATTERN,
            "--lyrics-format", LYRICS_FORMAT,
        ]

        if EMBED_COVER:
            cmd.append("--embed-cover")
        if SKIP_EXISTING:
            cmd.append("--skip-existing")

        subprocess.run(cmd)

    print("Синхронизация избранных треков успешно завершена!", flush=True)


if __name__ == "__main__":
    main()
