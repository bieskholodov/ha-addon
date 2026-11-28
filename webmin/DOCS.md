# Home Assistant Add-on: Webmin

Webmin is a web-based interface for system administration and file management inside a Docker container. Alongside the Webmin control panel, this add-on runs **Samba, SSH, FTP, NFS, and Cron** services for complete file sharing, remote terminal access, and task scheduling across your Home Assistant directories.

## Included Services & Ports

When started, the add-on automatically initializes the following services:

- **Webmin (`TCP 10000`)** — Web-based file manager, system monitor, and service controller (HTTPS).
- **SSH (`TCP 22` / configured port)** — Secure shell access for terminal commands and SFTP.
- **Samba / SMB (`TCP 139, 445`, `UDP 137, 138`)** — Windows/macOS network file sharing.
- **FTP (`TCP 21` + passive ports)** — Standard FTP file transfer (`vsftpd`).
- **NFS / RPC (`TCP/UDP 111, 2049`)** — Network File System sharing for Linux and media devices.
- **Cron** — Background task scheduler configurable via Webmin (*System -> Scheduled Cron Jobs*).

> **Note:** Make sure the ports used by SSH, Samba, or FTP do not conflict with other running Home Assistant add-ons (such as the official *Terminal & SSH* or *Samba share* add-ons). Adjust port mappings on the **Configuration** tab if needed.

## Installation

1. Add this repository to your Home Assistant Add-on Store.
2. Find the **Webmin** add-on and click **Install**.
3. Wait for the build process to complete (this may take a few minutes).

## Configuration

Before starting the add-on for the first time, go to the **Configuration** tab and set a secure password for the `root` user.

Example configuration:

```yaml
password: "MySuperSecretPassword123"
```

### Option: `password`

The password used to log in as the `root` user in the Webmin web interface, SSH, Samba, and FTP services. **Do not leave the default `changeme` password in production.**

## Usage

1. Start the add-on from the **Info** tab and check the **Log** tab to ensure all services (`cron`, `smbd`, `sshd`, `vsftpd`, `rpcbind`, `webmin`) start without errors.
2. Open your web browser and navigate to:
   ```text
   https://<YOUR_HOME_ASSISTANT_IP>:10000
   ```
   *(Make sure to use `https://`, not `http://`)*
3. Accept the browser security warning regarding the self-signed SSL certificate.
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

- **Network Security:** Because this add-on provides `root` access over Webmin, SSH, Samba, and FTP, **never expose these ports directly to the public internet**. Use a VPN (such as WireGuard or Tailscale) for remote access.
- **Container Isolation:** Because Home Assistant OS runs add-ons in isolated Docker containers, Webmin only manages the environment and files inside its own container and the mapped directories listed above. Changes made to container system settings (such as network interfaces, users, or system packages) will not affect the underlying Home Assistant OS host and will be reset when the add-on updates.
