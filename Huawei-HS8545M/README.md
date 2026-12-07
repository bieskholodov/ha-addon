# Huawei HS8545M — standalone monitor and control add-on

This add-on is a standalone web application for monitoring and carefully administering a Huawei HS8545M ONT/router. It does **not** install, bundle, or depend on the separate Home Assistant custom integration in [bieskholodov/Huawei-HS8545M](https://github.com/bieskholodov/Huawei-HS8545M).

## Install

1. Add `https://github.com/bieskholodov/ha-addon` under **Settings → Add-ons → Add-on Store → ⋮ → Repositories**.
2. Refresh the store and install **Huawei HS8545M**.
3. In the add-on options, enter the router's LAN address, Telnet username, and password.
4. Start the add-on and open the **Huawei Router** sidebar panel.

## Current features

- Read-only polling of system information, WAN information, optical statistics, MAC table, and DHCP user output.
- CPU/memory usage, optical Rx/Tx, temperature/voltage, and external IPv4 where the firmware output contains the expected fields.
- Diagnostic LED on/off and router reboot using the commands already validated for this device.
- Protocol diagnostics for standard management ports: Telnet (23), SSH (22), HTTP (80), and HTTPS (443).
- Read-only HTTP endpoint discovery for the root page, login page, random-count endpoint, and two observed CGI paths; reports response hashes and identifies repeated generic redirect pages.
- Read-only command evidence from the most recent successful polling cycle.

## Connection and security notes

- The add-on currently uses Telnet for CLI access. Telnet is unencrypted; keep it restricted to the trusted home LAN or an authenticated VPN.
- The diagnostics page checks TCP port reachability only. An open port does not prove that authentication works or that a configuration feature is supported.
- Authenticated HTTP management is not yet enabled. The discovery check sends only unauthenticated GET requests; it does not submit credentials or change router state. The exact Huawei login handshake and firmware-supported read/write endpoints must be verified before adding telecomadmin sessions, Wi-Fi changes, device blocking, DHCP/DNS edits, or other configuration writes.
- Do not expose Telnet or the add-on's direct web port to the public internet. Prefer Home Assistant Ingress on the local network and access over a VPN for remote use.
- Do not run unverified CLI commands or factory-reset operations. Keep router credentials private.

## Options

- `host`: router's LAN IP or hostname.
- `port`: Telnet port (normally 23).
- `username` / `password`: router credentials.
- `scan_interval`: polling interval in seconds.
- `command_timeout`: CLI command timeout in seconds.
- `http_enabled`: enables the read-only HTTP discovery button (default `true`).
- `http_port`: router HTTP port (default `80`).

## Firmware differences

Huawei and ISP-customized firmware builds can expose different commands, menus, and permissions. Treat the actual response from the target device as authoritative; generic manuals and open TCP ports are not enough to confirm a write operation.

License: MIT.
