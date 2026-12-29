# Home Assistant Add-ons

A collection of custom add-ons for **Home Assistant OS**: VPN access, music downloads, IPTV playlist management, web-based system administration, and a Linux desktop.

## Add-ons

| Add-on | Description | Documentation |
| --- | --- | --- |
| **[AmneziaWG Easy](./Amnezia)** | AmneziaWG VPN server with client management, configuration, QR codes, and a web interface. | [Setup guide](./Amnezia/README.md) |
| **[IDC IPTV Editor](./IDC-IPTV-Editor)** | Web-based M3U playlist editor with channel and group management, logos, link checks, IDC scanning, and a built-in player. | [README](./IDC-IPTV-Editor/README.md) |
| **[Yandex Music Downloader](./yandex_music_downloader)** | Home Assistant web interface for downloading and managing liked tracks from Yandex Music, with quality, cover, lyrics, and file-library options. | [README](./yandex_music_downloader/README.md) |
| **[Webmin](./webmin)** | Browser-based system administration and file management, including supported network and system services. | [Add-on configuration](./webmin/config.yaml) |
| **[Webtop XFCE (Russian)](./XFCE)** | Browser-accessible Linux XFCE desktop with Russian-language defaults and access to configured Home Assistant storage. | [Add-on configuration](./XFCE/config.yaml) |

## Install this repository

1. In Home Assistant, open **Settings → Add-ons → Add-on Store**.
2. Open the menu (⋮) and choose **Repositories**.
3. Add this repository URL:

   `https://github.com/bieskholodov/ha-addon`

4. Refresh the Add-on Store, choose an add-on, and install it.
5. Read the add-on's own documentation and review its options before starting it.

## Continuous integration

GitHub Actions workflows are maintained in [`.github/workflows`](./.github/workflows):

- **Addon validation** checks YAML syntax, required add-on files, and basic configuration metadata for every add-on.
- **Build and Publish Add-ons** builds and publishes configured images to GitHub Container Registry (GHCR).
- **IDC IPTV Editor Docker** builds and publishes the IPTV editor image.

The validation workflow can be run manually from the **Actions** tab, and also runs for relevant pushes and pull requests.

## Security

Some add-ons provide system-level access, network services, or file management. Review their permissions and configuration carefully. Do not expose administration interfaces directly to the public internet; prefer a trusted VPN or another secure access method. Use strong credentials and keep Home Assistant and add-ons updated.
