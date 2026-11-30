# Home Assistant Add-on Repository

A collection of custom system administration, VPN, and desktop environment add-ons for Home Assistant OS.

## Add-ons Included

### 1. [Webmin](./webmin)
A web-based system administration and file management control panel inside a Docker container.
* **Features:** Webmin control panel (HTTPS/HTTP), Samba (SMB), SSH/SFTP, FTP (`vsftpd`), NFS (`NFS-Ganesha`), Cron task scheduler, SMART drive monitoring, Docker CLI, and `ha` CLI.
* **Flexible Configuration:** Toggle individual services (`SSH`, `Samba`, `FTP`, `NFS`, `Cron`) on or off directly from the add-on configuration tab.

### 2. [XFCE](./XFCE)
A lightweight Linux desktop environment accessible directly from your browser.
* **Features:** Full XFCE4 graphical desktop, web-based access (noVNC / KasmVNC), pre-installed utilities, and persistent storage for desktop settings and files.

### 3. [WG Easy 15+](./wgeasy15plus)
All-in-one WireGuard VPN server with a modern web-based admin UI and Home Assistant Ingress support.
* **Features:** One-click client management, instant QR codes in the browser, real-time traffic statistics, IPv6 support, and `nftables` compatibility for modern Home Assistant OS kernels (6.18+).
* **Easy Initial Setup:** Configure admin credentials, external host, and UDP port directly from the add-on configuration tab (with English and Russian localization).

### 4. [AmneziaWG Easy](./amnezia_wg_easy)
All-in-one AmneziaWG VPN server with advanced traffic obfuscation (DPI bypass) and a built-in management Web UI.
* **Features:** Traffic obfuscation (`Jc`, `Jmin`, `Jmax`, `S1`, `S2`, `H1–H4`) to bypass Deep Packet Inspection, instant QR codes, `.conf` file downloads, real-time traffic statistics, and `nftables` compatibility for Home Assistant OS.
* **Easy Initial Setup:** Configure your external host/DDNS, masked Web UI password, default DNS, and VPN subnet directly from the add-on configuration tab (with English and Russian localization).

---

## Installation

1. Open your Home Assistant instance.
2. Navigate to **Settings** → **Add-ons** → **Add-on Store**.
3. Click the **⋮** (three dots) menu in the top-right corner and select **Repositories**.
4. Add the URL of this repository:
   ```text
   https://github.com/bieskholodov/ha-addon/
   ```
5. Click **Add**, close the dialog, and refresh the Add-on Store page.
6. Find **Webmin**, **XFCE**, **WG Easy 15+**, or **AmneziaWG Easy** in the list and click **Install**.

---

## Security & Support

* **High Privileges:** These add-ons are designed for advanced system administration and networking, requiring elevated container privileges (`host_network`, `NET_ADMIN`, `SYS_ADMIN`, `SYS_MODULE`, `full_access`, `apparmor: false`). A low security rating (1–2 out of 8) in Home Assistant is expected due to these required system capabilities.
* **Network Safety:** Never expose administration add-on ports (such as Webmin or XFCE) directly to the public internet. Always use a VPN (such as **AmneziaWG Easy**, **WG Easy 15+**, or Tailscale) for remote access.
