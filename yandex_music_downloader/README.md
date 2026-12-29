# Yandex Music Downloader UI

A Home Assistant add-on for downloading and managing music from Yandex Music through a built-in web interface. It can download your **Liked Tracks** or a selected playlist, manage local audio files, and work with **Syncthing** by keeping a portable playlist in sync with files added to or removed from the shared music folder.

## Features

- **Web interface:** view download progress, current activity, logs, and the current number of liked tracks.
- **Playlist and Likes sync:** choose a regular Yandex Music playlist or **Liked Tracks** as the synchronization source.
- **Library management:** browse, search, sort, paginate, select, and delete downloaded audio files.
- **Batch track actions:** browse liked tracks, download selected tracks, or remove selected tracks from Yandex Music favorites.
- **Audio quality:** select Lossless/FLAC when available, high quality, or economy quality.
- **Metadata and artwork:** configure file/folder naming, embed album artwork, and skip files that already exist.
- **Lyrics:** optionally save lyrics as TXT or timestamped LRC files.
- **Scheduled sync:** optionally synchronize the selected source daily at a chosen time, using the Home Assistant time zone.
- **Cleanup:** optionally remove local tracks missing from the selected source and remove audio files shorter than a configured duration.
- **MP3 conversion:** convert audio files already in the library to MP3 in a separate flat output folder. Original files are not modified and are not downloaded again for this operation.
- **Syncthing-compatible library:** keep the music folder shared with a phone or another device using Syncthing. The add-on detects external file changes and refreshes `MusicSync.m3u8` from existing MP3, FLAC, M4A, AAC, OGG, and WAV files; paths in the playlist are relative.

## Installation and setup

1. Install this repository in Home Assistant using the add-on repository URL: `https://github.com/bieskholodov/ha-addon`.
2. Install **Yandex Music Downloader UI** and open its configuration.
3. Enter your Yandex Music OAuth token.
4. Choose the audio quality and save the configuration.
5. Start the add-on and open its web interface.
6. Set the library folder (recommended: `/media/YandexLiked`), then load the playlist list and select the source you want to synchronize.

The add-on uses the Home Assistant `media` directory mapping. The default library location is `/media/YandexLiked`.

## Synchronization behavior

When synchronizing a selected playlist or **Liked Tracks**, the add-on compares the local library with the source's track metadata, downloads missing tracks, and can remove local audio files that are no longer present in the source after the source has been checked successfully. Use a dedicated library folder for this feature because files outside the selected source may be deleted when cleanup is enabled.

The `MusicSync.m3u8` file is rebuilt from audio files that currently exist in the library. External additions and deletions (for example, from a file manager or Syncthing) are detected by a background check, usually within about 30 seconds. Unchanged playlists are not rewritten unnecessarily.

For two-way file synchronization with a phone, install and configure Syncthing separately on the Home Assistant server and phone, and share the same music folder in **Send & Receive** mode. Keep `MusicSync.m3u8` inside the shared folder so the phone's music player can use the updated playlist. The add-on detects files added or deleted by Syncthing and rebuilds the playlist, typically within about 30 seconds. Syncthing itself transfers the files and handles deletion propagation according to its settings; this add-on does not connect to or control the Syncthing API and does not directly manage the phone's library.

## Quality options

- `2` — Lossless / FLAC when available
- `1` — High quality (AAC 192 kbps)
- `0` — Economy (AAC 64 kbps)

Availability of audio quality depends on the track and your Yandex Music account.

## Security and notes

- Treat your OAuth token as a password. Do not publish it or commit it to the repository.
- The web interface is provided through Home Assistant Ingress; the add-on also maps container port `8099` to host port `8091`.
- After a scheduled synchronization completes, the process may finish; use the add-on's configured schedule rather than assuming the web interface must remain busy continuously.
