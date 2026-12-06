# AmneziaWG Easy

A Home Assistant OS add-on that combines an AmneziaWG VPN server with the wg-easy web interface.

## Features

- Manage VPN clients from the web interface.
- Download client configuration files or display QR codes.
- Configure AmneziaWG traffic-obfuscation parameters.
- View client connection status and traffic statistics.
- Open the interface through Home Assistant Ingress or direct access on TCP port `51821`.
- Store VPN configuration and database files in the add-on's persistent configuration directory.

## Setup

1. Install the add-on and open its **Configuration** tab.
2. Set `wg_host` to the public IP address or DDNS hostname clients will use to reach your VPN.
3. Set a strong web-interface `password`. Adjust the DNS, VPN address range, and allowed IPs if needed.
4. Save the configuration and start the add-on.
5. Open the web interface from the Home Assistant sidebar, or use direct access if enabled.
6. Forward UDP port `51820` on your router to the Home Assistant host if clients must connect from outside your local network.

Keep the web interface private. Do not expose TCP port `51821` directly to the public internet.

## Configuration

| Option | Purpose |
| --- | --- |
| `wg_host` | Public IP address or DDNS hostname used by VPN clients |
| `username` | Web-interface login |
| `password` | Web-interface password |
| `wg_port` | VPN UDP port (default: `51820`) |
| `wg_default_dns` | DNS server assigned to clients |
| `wg_default_address` | IPv4 VPN client address range |
| `wg_default_ipv6_address` | IPv6 VPN client subnet (initial setup) |
| `wg_allowed_ips` | Networks routed through the VPN |
| `reset_data` | Reset stored data when explicitly requested |

See [DOCS.md](./DOCS.md) for additional configuration details.

## Upstream projects

- [wg-easy](https://github.com/wg-easy/wg-easy)
- [AmneziaWG](https://github.com/amnezia-vpn)
