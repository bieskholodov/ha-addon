# Home Assistant Add-on: AmneziaWG Easy

**AmneziaWG Easy (AmneziaWG + Web UI in one)** is an all-in-one self-hosted VPN server add-on for Home Assistant OS, maintained by **[bieskholodov](https://github.com)**. Built on top of the official **[wg-easy (`ghcr.io/wg-easy/wg-easy:15.5.0`)](https://github.com/wg-easy/wg-easy)** image and the open-source **[AmneziaWG (`amneziawg-go`)](https://github.com)** protocol (v2.0 / v3.1), it allows you to bypass Deep Packet Inspection (DPI) blocks while maintaining high connection speeds, `nftables` compatibility on modern kernels, and low battery consumption.

---

## ✨ Key Features

* **All-in-One Solution:** Combines the `amneziawg-go` userspace VPN server and the `wg-easy v15.5.0` management Web UI inside a single Home Assistant add-on without requiring custom host kernel modules.
* **Advanced Traffic Obfuscation (AWG 2.0 / 3.1):** Uses junk packets, random padding across all packet types (`Jc`, `Jmin`, `Jmax`, `S1–S4`), dynamic header ranges (`H1–H4`), and custom protocol mimicry signatures (`I1–I5` such as QUIC/DNS) to disguise VPN traffic as regular UDP sessions.
* **Home Assistant Ingress & Direct Access:** Seamlessly integrated into the Home Assistant sidebar via Ingress (with HTTPS reverse-proxy support) alongside optional direct access on port `51821`.
* **Instant Client Provisioning:** Create, enable/disable, set expiration dates, or delete VPN clients in seconds through a clean browser interface.
* **QR Codes & `.conf` Downloads:** One-click QR code generation for the official **AmneziaWG** mobile apps (iOS/Android) and direct `.conf` file downloads for Windows, macOS, Linux, and routers (Keenetic, OpenWrt, MikroTik).
* **Live Traffic Statistics:** Monitor connected clients, last handshake timestamps, and real-time Tx/Rx bandwidth graphs.
* **Multilingual Web UI:** Supports English, Russian, and other languages directly in the browser settings.
* **Persistent Storage & Backups:** All cryptographic keys, obfuscation parameters, and the SQLite database (`wg-easy.db`) are stored in `/addon_configs/2c5df461_amnezia_wg_easy` (mapped to `/etc/wireguard`) and automatically included in Home Assistant backups.

---

## ⚙️ Quick Start

1. Open the **Configuration** tab, set your external static IP address or DDNS domain in **`wg_host`**, and set an admin **`password`** for the Web UI.
2. Click **Save**, go to the **Info** tab, and click **Start**.
3. Click **Open Web UI** (via the Home Assistant sidebar or `http://<YOUR_HA_IP>:51821`) and log in as **`admin`** with your configured password.
4. Forward port **`51820/UDP`** on your router to your Home Assistant local IP address to allow external VPN connections.

---

## 📱 Compatible Client Apps

* **Android:** AmneziaWG (Google Play / APK) or AmneziaVPN
* **iOS / macOS:** AmneziaWG (App Store) or AmneziaVPN
* **Windows / Linux:** AmneziaWG Client or AmneziaVPN

---

## 👤 Author & Upstream Sources

* **Add-on Maintainer:** [bieskholodov](https://github.com)
* **Base Web UI Image:** `ghcr.io/wg-easy/wg-easy:15.5.0` ([wg-easy/wg-easy](https://github.com/wg-easy/wg-easy))
* **Protocol & Userspace Engine:** [amnezia-vpn/amneziawg-go](https://github.com) & [amnezia-vpn/amneziawg-tools](https://github.com)
