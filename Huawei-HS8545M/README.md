# Huawei HS8545M — standalone monitor and control add-on

This add-on is a standalone web application for monitoring and carefully administering a Huawei HS8545M ONT/router. It does **not** install, bundle, or depend on the separate Home Assistant custom integration in [bieskholodov/Huawei-HS8545M](https://github.com/bieskholodov/Huawei-HS8545M).

## Install

1. Add `https://github.com/bieskholodov/ha-addon` under **Settings → Add-ons → Add-on Store → ⋮ → Repositories**.
2. Refresh the store and install **Huawei HS8545M**.
3. In the add-on options, enter the router's LAN address, Telnet username, and password.
4. Start the add-on and open the **Huawei Router** sidebar panel.

## Current features

- Read-only polling of system information, WAN information, optical statistics, MAC table, and DHCP user output.
- Expanded **Scan router capabilities (read-only)** probes using command spellings listed by the HS8545M CLI help: Wi-Fi status/chip/MAC information, DHCP/DNS static-domain information, IPv4/IPv6 routes and neighbors, interfaces, connection tracking, firewall tables, PPPoE, and LAN port statistics. Failed Telnet probes are retried once on a fresh session, with a short pause between commands. Unsupported firmware commands are reported individually; the scan never sends configuration changes.
- CPU/memory usage, optical Rx/Tx, temperature/voltage, and external IPv4 where the firmware output contains the expected fields.
- Diagnostic LED on/off and router reboot using the commands already validated for this device.
- Protocol diagnostics for standard management ports: Telnet (23), SSH (22), HTTP (80), and HTTPS (443).
- Experimental HTTP session diagnostics: performs a user-initiated login attempt, keeps cookies in memory only, and probes a fixed set of known paths with GET requests only. Results distinguish waiting placeholders, probable login pages/session expiry, HTTP errors, and possible management content. A successful POST or HTTP 200 is not treated as proof of authentication.
- Read-only command evidence from the most recent successful polling cycle.
- Separate DHCP lease and MAC forwarding tables so bridge/ONT entries are not misreported as DHCP clients.
- One-click CLI help discovery (`?` and `display ?`) to inspect firmware-specific command help without sending configuration commands.
- Broad read-only capability scan covering firmware version, Wi-Fi state/associated stations, DHCP pools/static leases, DNS proxy/static domains, IPv4/IPv6 routes and neighbors, firewall tables, connections, LAN MACs and port statistics.
- A capability matrix that separates confirmed read-only data from unverified Wi-Fi, device-blocking, DHCP/DNS configuration, IPv6, routing, firewall, and port-forwarding features.

## Connection and security notes

- The add-on currently uses Telnet for CLI access. Telnet is unencrypted; keep it restricted to the trusted home LAN or an authenticated VPN.
- The diagnostics page checks TCP port reachability only. An open port does not prove that authentication works or that a configuration feature is supported.
- The CLI help discovery is exploratory: help output may be unsupported or incomplete and does not by itself validate a command.
- The capability scan sends only display/query commands observed in the router CLI help. Output is evidence for follow-up review, not proof that every feature is fully supported; configuration changes and device blocking remain disabled. SSH, HTTP-based management, Wi-Fi changes, device blocking, DHCP/DNS edits, IPv6, routing, firewall, port forwarding, and other configuration writes must be verified against the exact router firmware before being enabled in this app.
- Do not expose Telnet or the add-on's direct web port to the public internet. Prefer Home Assistant Ingress on the local network and access over a VPN for remote use.
- Do not run unverified CLI commands or factory-reset operations. Keep router credentials private.

## Options

- `host`: router's LAN IP or hostname.
- `port`: Telnet port (normally 23).
- `username` / `password`: router credentials.
- `scan_interval`: polling interval in seconds.
- `command_timeout`: CLI command timeout in seconds.

## Firmware differences

Huawei and ISP-customized firmware builds can expose different commands, menus, and permissions. Treat the actual response from the target device as authoritative; generic manuals and open TCP ports are not enough to confirm a write operation.

License: MIT.
