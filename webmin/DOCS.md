# Home Assistant Add-on: Webmin

Webmin is a web-based interface for system administration and file management inside a Docker container. Alongside the Webmin control panel, this add-on runs **Samba, SSH, FTP, NFS, and Cron** services for complete file sharing, remote terminal access, and task scheduling across your Home Assistant environment.

## Included Services & Ports

This add-on runs with `host_network: true`, meaning all services bind directly to your Home Assistant host's network interfaces on their default ports:

- **Webmin (`TCP 10000`)** — Web-based file manager, system monitor, and service controller (HTTPS/HTTP).
- **SSH (`TCP 22`)** — Secure shell access for terminal commands and SFTP.
- **Samba / SMB (`TCP 139, 445`, `UDP 137, 138`)** — Windows/macOS network file sharing.
- **FTP (`TCP 21`)** — Standard FTP file transfer (`vsftpd`).
- **NFS / RPC (`TCP/UDP 111, 2049`)** — Network File System sharing for Linux and media devices.
- **Cron** — Background task scheduler configurable via Webmin (*System -> Scheduled Cron Jobs*).

> **Important:** Because `host_network` is enabled, ensure no other add-ons (such as the official *Terminal & SSH* or *Samba share* add-ons) are already bound to ports `22`, `139`, or `445` on the host, or change the listening ports inside Webmin's service settings.

## Installation

1. Add this repository to your Home Assistant Add-on Store.
2. Find the **Webmin** add-on and click **Install**.
3. Wait for the build process to complete (this may take a few minutes).

## Configuration

Before starting the add-on for the first time, go to the **Configuration** tab and set a secure password for the `root` user.

Example configuration:

```yaml
password: "MySuperSecretPassword123"
ssl: true
certfile: "fullchain.pem"
keyfile: "privkey.pem"
```

### Option: `password`

The password used to log in as the `root` user in the Webmin web interface, SSH, Samba, and FTP services. **Do not leave the default `changeme` password in production.**

### Option: `ssl`

Enables or disables HTTPS for the Webmin web interface (`true` by default).

### Option: `certfile`

The certificate file located in your `/ssl` directory to use when `ssl` is enabled (default: `fullchain.pem`). If the file is not found, Webmin falls back to a self-signed SSL certificate.

### Option: `keyfile`

The private key file located in your `/ssl` directory to use when `ssl` is enabled (default: `privkey.pem`).

## Usage

1. Start the add-on from the **Info** tab and check the **Log** tab to ensure all services (`cron`, `smbd`, `sshd`, `vsftpd`, `rpcbind`, `webmin`) start without errors.
2. Click **OPEN WEB UI** on the **Info** tab, or open your web browser and navigate to:
   ```text
   https://<YOUR_HOME_ASSISTANT_IP>:10000
   ```
   *(Use `http://` if you set `ssl: false`)*
3. If using a self-signed certificate, accept the browser security warning.
4. Log in with the following credentials:
   - **Username:** `root`
   - **Password:** *(the password you set in the Configuration tab)*

## Mapped Directories

This add-on has read/write access to the following Home Assistant directories:

- `/config` — Home Assistant configuration files
- `/ssl` — SSL certificates
- `/addons` — Local add-ons
- `/share` — Shared folder across add-ons
- `/backup` — Home Assistant backups
- `/media` — Local media files

## Security & Limitations

- **High Privileges & Network Security:** This add-on runs with `host_network`, `full_access`, and Docker/Supervisor API access (`SYS_ADMIN`, `SYS_RAWIO`, `DAC_READ_SEARCH`) to allow full system and storage administration. **Never expose ports `10000`, `21`, `22`, or `445` directly to the public internet.** Always use a VPN (such as WireGuard or Tailscale) for remote access.
- **Container Persistence:** Changes made to the mapped Home Assistant directories (`/config`, `/share`, `/media`, etc.) are persistent. However, system packages or configuration files stored strictly inside the container's root filesystem will be reset when the add-on updates or rebuilds.
- **AppArmor:** AppArmor is intentionally disabled (apparmor: false) because Webmin, NFS, and Samba require elevated system capabilities (SYS_ADMIN, full_access) to manage host storage, network shares, and system services.
