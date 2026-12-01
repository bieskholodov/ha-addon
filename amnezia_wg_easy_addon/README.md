# AmneziaWG Easy — Home Assistant Add-on

All-in-one **AmneziaWG** VPN server with traffic obfuscation (DPI bypass) and a built-in Web UI for managing clients, QR codes, and traffic statistics.

## Features

- **DPI Traffic Obfuscation:** Built-in AmneziaWG protocol parameters (`Jc`, `Jmin`, `Jmax`, `S1`, `S2`, `H1`–`H4`) to bypass Deep Packet Inspection.
- **HAOS Kernel 6.18+ Ready:** Automatic `iptables-nft` switching and `FORWARD` chain rules compatible with modern Home Assistant OS kernels.
- **Persistent Storage:** All keys and `wg0.conf` are stored safely in `/addon_configs/<slug>`.

## Setup

1. Set **External Host (`wg_host`)** to your public IP or DDNS domain.
2. Set a strong **Web UI Password (`password`)**.
3. Forward UDP port **51820** (or your custom `wg_port`) on your router to your Home Assistant host.
4. Start the add-on and open the Web UI on port **51821**.
