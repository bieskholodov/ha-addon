from pathlib import Path

core_path = Path("/usr/lib/python3.14/site-packages/ymd/core.py")
if not core_path.exists():
    # Find the installed package without assuming the Python minor version.
    import ymd.core
    core_path = Path(ymd.core.__file__)

source = core_path.read_text(encoding="utf-8")
old = """    cover = None
    if track.cover_uri is not None:
        if cover_resolution == -1:
            cover_size = "orig"
        else:
            cover_size = f"{cover_resolution}x{cover_resolution}"
        cover_bytes = track.download_cover_bytes(size=cover_size)
        mime_type = guess_mime_type(cover_bytes)
        if mime_type is None:
            raise RuntimeError("Unknown cover mime type")
        album_cover = AlbumCover(data=cover_bytes, mime_type=mime_type)
        if embed_cover:
            album = track.albums[0] if track.albums else Album()
            if album.id and (cached_cover := covers_cache.get(album.id)):
                cover = cached_cover
            else:
                if album.id:
                    cover = covers_cache[album.id] = album_cover
        else:
            mime_suffix_dict = {MimeType.JPEG: ".jpg", MimeType.PNG: ".png"}
            file_suffix = mime_suffix_dict.get(album_cover.mime_type)
            if file_suffix is None:
                raise RuntimeError("Unknown mime type")
            cover_path = target_path.parent / ("cover" + file_suffix)
            if not cover_path.is_file():
                write_via_temporary_file(album_cover.data, cover_path)
"""
new = """    cover = None
    if track.cover_uri is not None:
        album = track.albums[0] if track.albums else Album()
        cached_cover = covers_cache.get(album.id) if embed_cover and album.id else None
        if cached_cover is not None:
            # Avoid a redundant network request for an album cover already downloaded.
            cover = cached_cover
        else:
            if cover_resolution == -1:
                cover_size = "orig"
            else:
                cover_size = f"{cover_resolution}x{cover_resolution}"
            cover_bytes = track.download_cover_bytes(size=cover_size)
            mime_type = guess_mime_type(cover_bytes)
            if mime_type is None:
                raise RuntimeError("Unknown cover mime type")
            album_cover = AlbumCover(data=cover_bytes, mime_type=mime_type)
            if embed_cover:
                if album.id:
                    cover = covers_cache[album.id] = album_cover
            else:
                mime_suffix_dict = {MimeType.JPEG: ".jpg", MimeType.PNG: ".png"}
                file_suffix = mime_suffix_dict.get(album_cover.mime_type)
                if file_suffix is None:
                    raise RuntimeError("Unknown mime type")
                cover_path = target_path.parent / ("cover" + file_suffix)
                if not cover_path.is_file():
                    write_via_temporary_file(album_cover.data, cover_path)
"""
if old not in source:
    raise SystemExit("Expected ymd.core.py cover block not found; refusing to patch an unknown version")
core_path.write_text(source.replace(old, new, 1), encoding="utf-8")
print(f"Patched album-cover cache in {core_path}")


# The upstream downloader's custom signed get-file-info request can still return
# preview clips for some accounts. Delegate this request to the official API
# client method introduced in yandex-music 3.3.1 instead.
api_path = core_path.parent / "api.py"
api_source = api_path.read_text(encoding="utf-8")
marker = "# HA_ADDON_OFFICIAL_FILE_INFO_PATCH"
if marker not in api_source:
    api_source += r'''

# HA_ADDON_OFFICIAL_FILE_INFO_PATCH
def get_download_info(track: Track, quality: ApiTrackQuality) -> CustomDownloadInfo:
    """Use the maintained yandex-music client implementation for full-track URLs."""
    quality_name = {
        ApiTrackQuality.LOW: "nq",
        ApiTrackQuality.NORMAL: "hq",
        ApiTrackQuality.LOSSLESS: "lossless",
    }.get(quality, str(quality))

    get_file_info = getattr(track, "get_file_info", None)
    if not callable(get_file_info):
        raise RuntimeError(
            "Установленная yandex-music не поддерживает track.get_file_info(); "
            "обновите образ дополнения."
        )

    # If Yandex rejects a particular quality for an otherwise visible track,
    # retry with standard lower qualities. This cannot bypass account/region
    # restrictions; it only handles quality-specific availability.
    quality_attempts = [quality_name]
    if quality_name == "lossless":
        quality_attempts.extend(["hq", "nq"])
    elif quality_name == "hq":
        quality_attempts.append("nq")

    response = None
    last_error = None
    used_quality = quality_name
    for candidate_quality in quality_attempts:
        try:
            response = get_file_info(
                quality=candidate_quality,
                codecs=list(FILE_FORMAT_MAPPING.keys()),
            )
            if response is not None:
                used_quality = candidate_quality
                break
        except Exception as exc:
            last_error = exc
            if type(exc).__name__ != "UnauthorizedError":
                raise
            if candidate_quality == quality_attempts[-1]:
                raise RuntimeError(
                    "Яндекс Музыка отклонила запрос полного аудио для качеств "
                    f"{', '.join(quality_attempts)}: {exc!r}. Возможно, полная "
                    "версия трека недоступна этому аккаунту или в этом регионе."
                ) from exc

    if response is None:
        if last_error is not None:
            raise last_error
        raise RuntimeError(
            f"Яндекс Музыка не вернула информацию о полном аудио "
            f"(quality tried: {', '.join(quality_attempts)})."
        )

    payload = getattr(response, "download_info", None) or response
    raw_codec = getattr(payload, "codec", None)
    file_format = FILE_FORMAT_MAPPING.get(str(raw_codec))
    if file_format is None:
        raise ValueError(f"Неизвестный кодек в ответе get_file_info: {raw_codec!r}")

    urls = list(getattr(payload, "urls", None) or [])
    if not urls:
        raise RuntimeError(
            f"get_file_info не вернул URL аудио (quality={quality_name}, codec={raw_codec})."
        )

    return CustomDownloadInfo(
        quality=str(getattr(payload, "quality", used_quality)),
        file_format=file_format,
        urls=urls,
        decryption_key=getattr(payload, "key", None),
        bitrate=int(getattr(payload, "bitrate", 0) or 0),
    )
'''
    api_path.write_text(api_source, encoding="utf-8")
    print(f"Patched official get_file_info in {api_path}")
else:
    print(f"Official get_file_info patch already present in {api_path}")


# Shared playlist URLs use owner/kind, while this ymd release passes the whole
# value to client.playlist() and silently assumes the current user owns it.
# Patch the installed CLI to call the API with the explicit owner when present.
cli_path = core_path.parent / "cli.py"
cli_source = cli_path.read_text(encoding="utf-8")
# Preserve the playlist owner from standard Yandex Music URLs such as
# /users/<owner>/playlists/<kind>; otherwise the CLI loses it and asks for
# the current user's playlist, which can produce playlist-not-found.
shared_regex = 'SHARED_PLAYLIST_RE = re.compile(r"/users/([^/]+)/playlists/([^/?]+)")'
if shared_regex not in cli_source:
    cli_source = cli_source.replace(
        'PLAYLIST_RE = re.compile(r"playlists/(.+)$")',
        'PLAYLIST_RE = re.compile(r"playlists/(.+)$")\n' + shared_regex,
        1,
    )

old_url_playlist = """        elif match := PLAYLIST_RE.search(path):
            args.playlist_id = match.group(1)"""
new_url_playlist = """        elif match := SHARED_PLAYLIST_RE.search(path):
            args.playlist_id = f"{match.group(1)}/{match.group(2)}"
        elif match := PLAYLIST_RE.search(path):
            args.playlist_id = match.group(1)"""
if old_url_playlist in cli_source:
    cli_source = cli_source.replace(old_url_playlist, new_url_playlist, 1)
    print("Patched playlist URL parsing to preserve owner and playlist kind")
elif new_url_playlist not in cli_source:
    print("WARNING: could not find expected playlist URL parser block; owner parsing patch not applied")

old_playlist_call = "playlist = client.playlist(args.playlist_id)"
new_playlist_call = """if "/" in str(args.playlist_id):
            playlist_owner, playlist_kind = str(args.playlist_id).split("/", 1)
            playlist = client.users_playlists(playlist_kind, user_id=playlist_owner)
        else:
            playlist = client.playlist(args.playlist_id)"""
if old_playlist_call in cli_source:
    cli_source = cli_source.replace(old_playlist_call, new_playlist_call, 1)
    print(f"Patched shared-playlist owner handling in {cli_path}")
elif "playlist_owner, playlist_kind" in cli_source:
    print(f"Shared-playlist owner handling already patched in {cli_path}")
else:
    print(f"WARNING: could not find expected playlist call in {cli_path}; shared playlist owner patch not applied")

cli_path.write_text(cli_source, encoding="utf-8")


# Ensure the destination directory exists immediately before writing a temporary file.
# The downloader may encounter a directory removed or not created by an earlier step.
# HA_ADDON_CREATE_TARGET_DIRECTORY_PATCH
core_source = core_path.read_text(encoding="utf-8")
old_write = """    try:
        temporary_file.write_bytes(data)"""
new_write = """    try:
        # HA_ADDON_CREATE_TARGET_DIRECTORY_PATCH
        target_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_file.write_bytes(data)"""
if marker not in core_source:
    if old_write not in core_source:
        raise SystemExit("Expected temporary-file writer block not found; refusing to patch unknown source")
    core_source = core_source.replace(old_write, new_write, 1)
    core_path.write_text(core_source, encoding="utf-8")
    print(f"Patched destination directory creation in {core_path}")
else:
    print("Destination directory creation patch already present")
