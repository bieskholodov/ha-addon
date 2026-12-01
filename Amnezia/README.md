# Home Assistant Add-on: AmneziaWG Easy

A VPN server supporting the **AmneziaWG** protocol (traffic obfuscation for DPI circumvention) with a clean web interface for managing clients and generating QR codes.

This add-on runs in userspace mode (`amneziawg-go`), meaning it does not require compiling or installing custom kernel modules on Home Assistant OS.

---

## ⚙️ Installation & Startup

1. Open the **Configuration** tab and fill in the required options (detailed below).
2. Click **Save**.
3. Go to the **Info** tab and click **Start**.
4. Click **Open Web UI** (or navigate to `http://<YOUR_HA_IP>:51821`).

---

## 🔧 Configuration Options

### `wg_host` (Required)
The public static IP address of your router or your domain name (DDNS) that clients will use to connect to the server from the internet.
*Example:* `://example.com` or `203.0.113.45`

### `password_hash` (Optional)
A bcrypt password hash to protect the web interface.
* If left empty, the web UI will be accessible without a password (in this case, **do not** forward port `51821` to the internet).
* You can generate a hash on any machine with Docker installed using the following command:
  ```bash
  docker run --rm ghcr.io/wg-easy/wg-easy wgpw 'YOUR_PASSWORD'
  ```

### `wg_default_dns`
The DNS server that will be automatically assigned to newly created client configurations.
*Default:* `1.1.1.1`

### `wg_default_address`
The subnet used to assign internal VPN IP addresses to connected clients.
*Default:* `10.8.0.x`

---

## 🌐 Network Setup (Port Forwarding)

To allow external devices to connect to your VPN, configure Port Forwarding on your router:

| External Port | Internal Port | Protocol | Purpose |
| :--- | :--- | :--- | :--- |
| `51820` | `51820` | **UDP** | Required. AmneziaWG VPN tunnel traffic |
| `51821` | `51821` | **TCP** | *Not recommended to expose.* Web management UI |

---

## 💾 Data Persistence & Backups

All cryptographic keys, obfuscation parameters (`Jc`, `Jmin`, `Jmax`, `S1`, `S2`, `H1-H4`), and client profiles are stored in the persistent add-on configuration directory:
`/addon_configs/local_amnezia_wg_easy/awg-data`

This directory is automatically included in standard Home Assistant backups.
