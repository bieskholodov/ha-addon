# Home Assistant Add-ons

Custom add-ons for Home Assistant OS.

## Add-ons

- **[AmneziaWG Easy](./Amnezia)** — VPN server with AmneziaWG traffic obfuscation, client configuration, QR codes, and a web interface.
- **[IDC IPTV Editor](./IDC-IPTV-Editor)** — local M3U channel editor for names, descriptions, groups, logos, sorting, and hiding channels. It never modifies the source playlist.
- **[Huawei HS8545M](./Huawei-HS8545M)** — standalone router monitor and control application with its own web UI; does not require the Home Assistant custom integration.
- **[Webmin](./webmin)** — web-based system administration and file management.
- **[XFCE](./XFCE)** — Linux desktop accessible through a web browser.

## Installation

1. In Home Assistant, open **Settings → Add-ons → Add-on Store**.
2. Open the menu (⋮) and select **Repositories**.
3. Add this repository: `https://github.com/bieskholodov/ha-addon`.
4. Refresh the Add-on Store, select an add-on, and install it.

## Huawei HS8545M

Install and start the add-on, then configure router host/IP, Telnet port, username and password in its configuration. Open the **Huawei Router** sidebar panel to view metrics and connected devices or use supported control actions. The app runs independently; the separate Huawei WAP Control integration is optional and is not installed or modified by this add-on. Router firmware must support the Telnet CLI commands used by the app.

## Security

These add-ons provide system or network services and may require elevated permissions. Review each add-on's documentation and configuration before use. Do not expose router Telnet or Home Assistant administration directly to the public internet; use a trusted VPN or another secure access method.
