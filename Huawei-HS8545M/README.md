# Huawei HS8545M — Home Assistant Add-on

This add-on bundles the **Huawei WAP Control** custom integration from [bieskholodov/Huawei-HS8545M](https://github.com/bieskholodov/Huawei-HS8545M). It installs the integration into Home Assistant's configuration directory and provides an Ingress status page.

## Install

1. Add repository `https://github.com/bieskholodov/ha-addon` in **Settings → Add-ons → Add-on Store → ⋮ → Repositories**.
2. Refresh the store and install **Huawei HS8545M**.
3. Keep **Install integration automatically** enabled and start the add-on.
4. Open the **Huawei Router** sidebar panel and confirm the integration is installed.
5. Restart Home Assistant.
6. Open **Settings → Devices & services → Add integration**, search for **Huawei WAP Control**, and enter the router's address and Telnet credentials.

## Options

- `install_integration` (default `true`): install only if no integration folder exists.
- `update_existing` (default `false`): replace existing integration files on startup after backing them up under `/data/backups`.
- The sidebar's **Install / update integration** button explicitly requests an update and backs up existing files first.

The add-on does not reset router settings or modify stored integration credentials. Existing files are not overwritten during ordinary startup. After any integration update, restart Home Assistant.

The bundled integration supports sensors, connected-device tracking, diagnostic LED control, and reboot/update buttons subject to router firmware/Telnet support. Automated checks cannot replace testing against a physical HS8545M router.

License: MIT. The integration is maintained in the upstream repository linked above.
