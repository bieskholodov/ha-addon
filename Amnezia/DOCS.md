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

## ⚠️ Important: Add-on Options vs. Web UI Settings

The add-on options below are **initialization values**, not a live synchronization mechanism. The script passes them to `wg-easy` only when `wg-easy.db` does not exist and unattended first-time setup is enabled with an initial password. Once the database exists, changing and saving these Home Assistant add-on options does **not** rewrite the existing database or apply the new values to the running application.

- **Server host and UDP port:** change the corresponding settings in the AmneziaWG Easy Web UI under **Admin → Settings** when needed; also verify router port forwarding after changing the port.
- **DNS and Allowed IPs:** change the relevant defaults in **Admin → Settings** if supported by the installed app version, then export/download updated client profiles. Previously downloaded profiles are not modified automatically.
- **IPv4 and IPv6 client subnets:** these are initial address-pool values. Changing a subnet after clients exist requires a planned migration of server and client addresses; changing the add-on option alone does not migrate them.
- **Admin username/password:** these options create the initial account only. Manage existing credentials in the Web UI.
- **`reset_data`:** destructive; it can erase the database and client data. Use only when you intentionally want a fresh installation.

Do not delete or reset the database just to apply an ordinary setting change. Prefer the Web UI for settings it supports and re-export client profiles when necessary.
## 🔧 Configuration Options

### `wg_host` (Required)
The public static IP address of your router or your DDNS domain name that clients will use to connect from the internet during initial setup. After the database exists, change the server address in **Admin → Settings** in the Web UI and update client profiles as needed.
*Example:* `vpn.example.com` or `203.0.113.45`

### `password` (Optional, Recommended)
Plain-text password used to automatically create the initial administrator account on first startup (masked in the Home Assistant UI). It does not change an existing account's password; manage existing credentials in the Web UI.
* If left empty on the first launch, the web interface will present an interactive setup wizard in your browser to create your admin username and password.

### `wg_port`
Initial UDP port on which the AmneziaWG server listens for incoming VPN connections. After setup, change the port in **Admin → Settings** and update router port forwarding if required.
*Default:* `51820`

### `wg_default_dns`
Initial DNS server(s) for client configurations. After database creation, change the relevant setting in the Web UI if available and export client profiles again; this add-on option does not rewrite existing profiles.
*Default:* `1.1.1.1`

### `wg_default_address`
The initial virtual IPv4 subnet used to assign internal VPN addresses to clients when the database is first created. Changing this add-on option later does not migrate existing addresses.
*Default:* `10.8.0.x`

### `wg_default_ipv6_address`
The initial IPv6 CIDR used to assign internal IPv6 addresses to VPN clients.
*Default:* `fdcc:ad94:bacf:61a4::cafe:0/112`

IPv4 and IPv6 CIDRs must both be supplied for unattended setup. This option is applied only when the database is first initialized. Changing it later does not migrate an existing server or client addresses; plan the migration before changing an in-use subnet. The default subnet matches the `fdcc:ad94:bacf:61a4::cafe:1` server and `...::cafe:2` client address scheme.

### `wg_allowed_ips`
Initial `AllowedIPs` routing rule for client configurations (`0.0.0.0/0` routes all IPv4 traffic through the VPN; `::/0` routes all IPv6 traffic). This add-on option is used during first-time setup; it does not rewrite existing profiles. Where supported, change defaults in **Admin → Settings** in the Web UI and export profiles again.
*Default:* `0.0.0.0/0, ::/0`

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
