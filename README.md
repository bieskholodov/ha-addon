# Home Assistant Add-on Repository

A collection of custom system administration and desktop environment add-ons for Home Assistant OS.

## Add-ons Included

### 1. [Webmin](./webmin)
A web-based system administration and file management control panel inside a Docker container.
* **Features:** Webmin control panel (HTTPS/HTTP), Samba (SMB), SSH/SFTP, FTP (`vsftpd`), NFS (`NFS-Ganesha`), Cron task scheduler, SMART drive monitoring, Docker CLI, and `ha` CLI.
* **Flexible Configuration:** Toggle individual services (`SSH`, `Samba`, `FTP`, `NFS`, `Cron`) on or off directly from the add-on configuration tab.

### 2. [XFCE](./XFCE)
A lightweight Linux desktop environment accessible directly from your browser.
* **Features:** Full XFCE4 graphical desktop, web-based access (noVNC / KasmVNC), pre-installed utilities, and persistent storage for desktop settings and files.

---

## Installation

1. Open your Home Assistant instance.
2. Navigate to **Settings** → **Add-ons** → **Add-on Store**.
3. Click the **⋮** (three dots) menu in the top-right corner and select **Repositories**.
4. Add the URL of this repository:
   ```text
   [https://github.com](https://github.com/bieskholodov/ha-addon/)
   ```
5. Click **Add**, close the dialog, and refresh the Add-on Store page.
6. Find **Webmin** or **XFCE** in the list and click **Install**.

---

## Security & Support

* **High Privileges:** These add-ons are designed for advanced system administration and require elevated container privileges (`host_network`, `SYS_ADMIN`, `full_access`, `apparmor: false`). A low security rating (1–2 out of 8) in Home Assistant is expected due to these required system capabilities.
* **Network Safety:** Never expose add-on ports directly to the public internet. Always use a VPN (such as WireGuard or Tailscale) for remote access.

