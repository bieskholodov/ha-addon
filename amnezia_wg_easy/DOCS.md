# Home Assistant Add-on: AmneziaWG Easy

**AmneziaWG Easy (AmneziaWG + Web UI in one)** is an all-in-one self-hosted VPN server add-on for Home Assistant OS. Built on the open-source **AmneziaWG** protocol (a fork of WireGuard with advanced traffic obfuscation), it allows you to bypass Deep Packet Inspection (DPI) blocks while maintaining high connection speeds and low battery consumption.

---

## ✨ Key Features

* **All-in-One Solution:** Combines the AmneziaWG VPN server and a modern management Web UI inside a single Home Assistant add-on.
* **Advanced Traffic Obfuscation (DPI Bypass):** Uses junk packets, random padding, and custom packet headers (`Jc`, `Jmin`, `Jmax`, `S1`, `S2`, `H1–H4`) to disguise VPN traffic as regular UDP sessions.
* **Instant Client Provisioning:** Create, enable/disable, or delete VPN clients in seconds through a clean browser interface.
* **QR Codes & `.conf` Downloads:** One-click QR code generation for the official **AmneziaWG** mobile apps (iOS/Android) and direct `.conf` file downloads for Windows, macOS, Linux, and routers (Keenetic, OpenWrt, MikroTik).
* **Live Traffic Statistics:** Monitor connected clients, last handshake timestamps, and real-time bandwidth graphs.
* **Bilingual Web UI:** Automatically adapts to English or Russian based on your browser language.
* **Persistent Storage & Backups:** All cryptographic keys, obfuscation parameters, and client profiles are stored in `/addon_configs/local_amnezia_wg_easy/awg-data` and automatically included in Home Assistant backups.

---

## ⚙️ Quick Start

1. Open the **Configuration** tab, set your external IP address or DDNS domain in **`wg_host`**, and optionally set a **`password`** for the Web UI.
2. Click **Save**, go to the **Info** tab, and click **Start**.
3. Click **Open Web UI** (or navigate to `http://<YOUR_HA_IP>:51821`) to create your first VPN client.
4. Forward port **`51820/UDP`** on your router to your Home Assistant local IP address to allow external connections.

---

## 📱 Compatible Client Apps

* **Android:** AmneziaWG (Google Play / APK) or AmneziaVPN
* **iOS / macOS:** AmneziaWG (App Store) or AmneziaVPN
* **Windows / Linux:** AmneziaWG Client or AmneziaVPN
