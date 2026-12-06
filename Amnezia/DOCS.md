# Home Assistant Add-on: AmneziaWG Easy

A self-hosted VPN server supporting the **AmneziaWG (v2.0 / v3.1)** protocol — advanced traffic obfuscation for Deep Packet Inspection (DPI) circumvention — built on top of the project image **`ghcr.io/bieskholodov/amneziawg-easy@sha256:fb5461274ae58d820ce431df275ee961cee87f6aadf6987a2d30569f1b9027be`** and compiled with **`amneziawg-go`** and **`amneziawg-tools`** (`awg`).

Because it runs in userspace mode (`amneziawg-go`), it works out of the box on modern Home Assistant OS kernels (6.18+ with `nftables`) without compiling custom host kernel modules.

---

## ⚙️ Installation & Startup

1. Open the **Configuration** tab and fill in the required options (detailed below).
2. Click **Save**.
3. Go to the **Info** tab and click **Start**.
4. Click **Open Web UI** (accessible directly inside Home Assistant via **Ingress** or via `http://<YOUR_HA_IP>:51821`).
5. Log in using username **`admin`** and the password you set in the configuration tab.

---

## ⚠️ Important: Initial Setup Only

The options below are primarily initialization defaults. They are passed to `wg-easy` only when `wg-easy.db` does not exist and the add-on is performing unattended first-time setup (with an initial password configured). Changing these options after the database has been created does **not** automatically update the existing database, server settings, administrator account, or client profiles. Review **Admin → Settings** in the Web UI and regenerate client profiles where necessary. The `reset_data` option is destructive and should only be used when you intentionally want to erase the existing database and client data.

## 🔧 Configuration Options

### `wg_host` (Required)
The public static IP address of your router or your DDNS domain name that clients will use to connect from the internet.
*Example:* `vpn.example.com` or `203.0.113.45`

### `password` (Optional, Recommended)
Plain-text password used to automatically create the initial `admin` account on first startup (masked in the Home Assistant UI).
* If left empty on the first launch, the web interface will present an interactive setup wizard in your browser to create your admin username and password.

### `wg_port`
The UDP port on which the AmneziaWG server listens for incoming VPN connections.
*Default:* `51820`

### `wg_default_dns`
The DNS server(s) automatically assigned to newly created client configurations.
*Default:* `1.1.1.1`

### `wg_default_address`
The virtual IPv4 subnet used to assign internal VPN addresses to connected clients.
*Default:* `10.8.0.x`

### `wg_default_ipv6_address`
The IPv6 CIDR used to assign internal IPv6 addresses to VPN clients during initial unattended setup.
*Default:* `fdcc:ad94:bacf:61a4::cafe:0/112`

IPv4 and IPv6 CIDRs must both be supplied for unattended setup. This option applies only when the database is initialized for the first time; it does not overwrite an existing `wg-easy.db` or change existing clients. The default subnet matches the `fdcc:ad94:bacf:61a4::cafe:1` server and `...::cafe:2` client address scheme.

### `wg_allowed_ips`
Default `AllowedIPs` routing rule placed into client configurations (`0.0.0.0/0` routes all traffic through the VPN; change to your local subnet for split-tunneling).
*Default:* `0.0.0.0/0`

### `reset_data`
When set to `true`, performs a one-time wipe of existing keys, client profiles, and the SQLite database. A persistent marker prevents repeated deletion on every restart; set it back to `false` after the reset so you can trigger a future reset intentionally. This operation is destructive.
*Default:* `false`

---

Changing initialization options after the database has been initialized does not overwrite the application database automatically. Review **Admin → Settings** in the Web UI when changing these values; existing client profiles may need to be regenerated.

## 🛡️ AmneziaWG Obfuscation Parameters

On first startup, the server automatically generates unique cryptographic keys and random **AmneziaWG 2.0** obfuscation parameters (`Jc`, `Jmin`, `Jmax`, `S1–S4`, and dynamic header ranges `H1–H4`).

You can view or fine-tune these values—as well as configure custom protocol mimicry signatures (`I1–I5` such as QUIC/DNS headers)—directly inside the Web UI under **Admin → Settings → WireGuard / AmneziaWG**.

---

## 🌐 Network Setup (Port Forwarding)

To allow external devices to connect to your VPN server, configure Port Forwarding on your router:

| External Port | Internal Port | Protocol | Purpose |
| :--- | :--- | :--- | :--- |
| `51820` | `51820` | **UDP** | **Required.** AmneziaWG VPN tunnel traffic |
| `51821` | `51821` | **TCP** | *Optional (Not recommended to expose).* Direct Web UI access outside Ingress |

---

## 💾 Data Persistence & Backups

All server keys, obfuscation settings, client profiles, and the SQLite database (`wg-easy.db`) are stored in the persistent add-on configuration directory:
`/addon_configs/2c5df461_amnezia_wg_easy` (mapped to `/etc/wireguard` inside the container).

This directory is automatically included in standard Home Assistant backups.

---

## 👤 Credits & Upstream Sources

* **Add-on Maintainer:** [bieskholodov](https://github.com)
* **Base Image:** `ghcr.io/bieskholodov/amneziawg-easy@sha256:fb5461274ae58d820ce431df275ee961cee87f6aadf6987a2d30569f1b9027be` ([AmneziaWG-Easy](https://github.com/bieskholodov/AmneziaWG-Easy))
* **AmneziaWG Userspace & Tools:** [amnezia-vpn/amneziawg-go](https://github.com) & [amnezia-vpn/amneziawg-tools](https://github.com)
