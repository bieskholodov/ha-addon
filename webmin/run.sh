#!/usr/bin/with-contenv bashio

# 0. Русская локаль и токены Home Assistant CLI для всех сессий
export LANG=ru_RU.UTF-8 LANGUAGE=ru_RU:ru LC_ALL=ru_RU.UTF-8
printf "LANG=ru_RU.UTF-8\nLANGUAGE=ru_RU:ru\nLC_ALL=ru_RU.UTF-8\n" > /etc/default/locale

for rc in /etc/profile /etc/bash.bashrc /root/.bashrc; do
    touch "$rc"
    sed -i '/^export \(SUPERVISOR_TOKEN\|HASSIO_TOKEN\|LANG\|LANGUAGE\|LC_ALL\)=/d' "$rc"
    printf "export LANG=ru_RU.UTF-8\nexport LANGUAGE=ru_RU:ru\nexport LC_ALL=ru_RU.UTF-8\n" >> "$rc"
    if [ -n "${SUPERVISOR_TOKEN:-}" ]; then
        printf "export SUPERVISOR_TOKEN=%s\nexport HASSIO_TOKEN=%s\n" "${SUPERVISOR_TOKEN}" "${SUPERVISOR_TOKEN}" >> "$rc"
    fi
done

# 1. Постоянное хранилище конфигов в /data/webmin_persist (через циклы)
PERSIST="/data/webmin_persist"
mkdir -p "${PERSIST}"/{etc_webmin,cron_tabs,etc_samba,var_lib_samba,etc_ssh,root_ssh,etc_ftp,etc_ganesha}

link_persist() {
    local sys_path="$1" persist_sub="$2"
    if [ -d "$sys_path" ] && [ ! -L "$sys_path" ]; then
        [ -z "$(ls -A "${PERSIST}/${persist_sub}")" ] && cp -a "${sys_path}/." "${PERSIST}/${persist_sub}/" 2>/dev/null || true
        rm -rf "$sys_path"
    fi
    ln -sfn "${PERSIST}/${persist_sub}" "$sys_path"
}

mkdir -p /var/spool/cron /var/log/samba /run/samba /run/sshd /var/run/vsftpd/empty /run/sendsigs.omit.d /var/run/ganesha /var/log/ganesha

link_persist /etc/webmin etc_webmin
link_persist /var/spool/cron/crontabs cron_tabs
link_persist /etc/samba etc_samba
link_persist /var/lib/samba var_lib_samba
link_persist /etc/ssh etc_ssh
link_persist /root/.ssh root_ssh
link_persist /etc/ganesha etc_ganesha

# Права для Cron и SSH
chmod 1730 "${PERSIST}/cron_tabs" && chown root:crontab "${PERSIST}/cron_tabs"
[ -f "${PERSIST}/cron_tabs/root" ] && chown root:crontab "${PERSIST}/cron_tabs/root" && chmod 600 "${PERSIST}/cron_tabs/root"
chmod 700 "${PERSIST}/root_ssh"
ssh-keygen -A >/dev/null 2>&1 || true

# Настройка SSH и FTP (разрешаем вход для root)
sed -i 's/^#*PermitRootLogin.*/PermitRootLogin yes/; s/^#*PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config
grep -q "^PermitRootLogin" /etc/ssh/sshd_config || echo "PermitRootLogin yes" >> /etc/ssh/sshd_config
[ -f /etc/ftpusers ] && sed -i '/^root$/d' /etc/ftpusers

# Дефолтный конфиг FTP (если ещё не создан)
if [ ! -f "${PERSIST}/etc_ftp/vsftpd.conf" ]; then
    cat << 'EOF' > "${PERSIST}/etc_ftp/vsftpd.conf"
listen=YES
listen_ipv6=NO
anonymous_enable=NO
local_enable=YES
write_enable=YES
local_umask=022
local_root=/
dirmessage_enable=YES
use_localtime=YES
xferlog_enable=YES
connect_from_port_20=YES
chroot_local_user=NO
secure_chroot_dir=/var/run/vsftpd/empty
pam_service_name=vsftpd
pasv_enable=YES
pasv_min_port=21100
pasv_max_port=21110
EOF
fi
ln -sf "${PERSIST}/etc_ftp/vsftpd.conf" /etc/vsftpd.conf

# Дефолтный конфиг NFS (если ещё не создан)
if [ ! -f "${PERSIST}/etc_ganesha/ganesha.conf" ]; then
    cat << 'EOF' > "${PERSIST}/etc_ganesha/ganesha.conf"
NFS_Core_Param {
    Enable_NLM = false;
    Enable_RQUOTA = false;
    Protocols = 3, 4;
}
EXPORT {
    Export_Id = 1;
    Path = /media;
    Pseudo = /media;
    Access_Type = RW;
    Squash = No_Root_Squash;
    SecType = sys;
    Disable_ACL = true;
    Transports = TCP, UDP;
    FSAL { Name = VFS; }
    CLIENT { Clients = *; Access_Type = RW; Squash = No_Root_Squash; }
}
EXPORT {
    Export_Id = 2;
    Path = /share;
    Pseudo = /share;
    Access_Type = RW;
    Squash = No_Root_Squash;
    SecType = sys;
    Disable_ACL = true;
    Transports = TCP, UDP;
    FSAL { Name = VFS; }
    CLIENT { Clients = *; Access_Type = RW; Squash = No_Root_Squash; }
}
EOF
fi

# 2. Пароль root для системы, Webmin, SSH, Samba и FTP
PASSWORD=$(bashio::config 'password')
echo "root:${PASSWORD}" | chpasswd
printf "%s\n%s\n" "${PASSWORD}" "${PASSWORD}" | smbpasswd -a -s root >/dev/null 2>&1 || true

echo "root:x:0" > /etc/webmin/miniserv.users && chmod 600 /etc/webmin/miniserv.users
echo "root: *" > /etc/webmin/webmin.acl && chmod 600 /etc/webmin/webmin.acl

# 3. Очистка Ingress и настройка Webmin в стандартный режим
sed -i '/^\(referers_none\|relative_redir\|webprefix\|webprefixnoredir\)=/d' /etc/webmin/config
echo "referers_none=1" >> /etc/webmin/config

sed -i '/^\(nofork\|no_pam\|userfile\|cookiepath\|cookie_same_site\|xframe_options\|trust_real_ip\|ssl_redirect\|session\|always_auth_user\|anonymous\|remoteuser\|userfile_remote\|allow\|websockets\|ssl\|keyfile\|certfile\)=/d' /etc/webmin/miniserv.conf
cat << 'EOF' >> /etc/webmin/miniserv.conf
nofork=1
userfile=/etc/webmin/miniserv.users
session=1
websockets=1
EOF

# 4. Настройка SSL
if bashio::config.true 'ssl'; then
    CERTFILE="/ssl/$(bashio::config 'certfile')"
    KEYFILE="/ssl/$(bashio::config 'keyfile')"
    echo "ssl=1" >> /etc/webmin/miniserv.conf
    if [ -f "${CERTFILE}" ] && [ -f "${KEYFILE}" ]; then
        bashio::log.info "Подключение пользовательских SSL-сертификатов из /ssl..."
        printf "keyfile=%s\ncertfile=%s\n" "${KEYFILE}" "${CERTFILE}" >> /etc/webmin/miniserv.conf
    else
        bashio::log.warning "Файлы сертификатов не найдены. Используется встроенный сертификат Webmin."
    fi
else
    bashio::log.info "SSL отключен. Webmin работает по HTTP на порту 10000."
    echo "ssl=0" >> /etc/webmin/miniserv.conf
fi

# 5. Запуск всех фоновых служб и Webmin
bashio::log.info "Запуск служб: Cron, Samba, SSH, FTP, NFS..."
service cron start
service smbd start || smbd -D
service nmbd start || nmbd -D
service ssh start || /usr/sbin/sshd
service vsftpd start || /usr/sbin/vsftpd /etc/vsftpd.conf &
service rpcbind start || /sbin/rpcbind -w
/usr/bin/ganesha.nfsd -f /etc/ganesha/ganesha.conf -L /var/log/ganesha/ganesha.log

bashio::log.info "Запуск Webmin..."
exec /usr/share/webmin/miniserv.pl /etc/webmin/miniserv.conf
