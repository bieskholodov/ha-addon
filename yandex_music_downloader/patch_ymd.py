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
