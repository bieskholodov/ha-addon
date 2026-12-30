#!/usr/bin/with-contenv bashio

# Проверка пароля: не запускать аддон с пустым или стандартным паролем.
PASS=$(bashio::config 'password')
if [ -z "$PASS" ] || [ "$PASS" = "changeme" ]; then
    bashio::log.error "Задайте собственный пароль в настройках аддона Webmin (параметр password)."
    exit 1
fi

# 0. Локаль и токены HA CLI
export LANG=ru_RU.UTF-8 LANGUAGE=ru_RU:ru LC_ALL=ru_RU.UTF-8
printf "LANG=ru_RU.UTF-8\nLANGUAGE=ru_RU:ru\nLC_ALL=ru_RU.UTF-8\n" > /etc/default/locale
for rc in /etc/profile /etc/bash.bashrc /root/.bashrc; do
    touch "$rc"
    sed -i '/^export \(SUPERVISOR_TOKEN\|HASSIO_TOKEN\|LANG\|LANGUAGE\|LC_ALL\)=/d' "$rc"
    printf "export LANG=ru_RU.UTF-8\nexport LANGUAGE=ru_RU:ru\nexport LC_ALL=ru_RU.UTF-8\n" >> "$rc"
    [ -n "${SUPERVISOR_TOKEN:-}" ] && printf "export SUPERVISOR_TOKEN=%s\nexport HASSIO_TOKEN=%s\n" "$SUPERVISOR_TOKEN" "$SUPERVISOR_TOKEN" >> "$rc"
done

# 1. Постоянное хранилище и симлинки
P="/data/webmin_persist"
mkdir -p "$P"/{etc_webmin,cron_tabs,etc_samba,var_lib_samba,etc_ssh,root_ssh,etc_ftp,etc_ganesha} \
         /var/spool/cron /var/log/samba /run/samba /run/sshd /var/run/vsftpd/empty /run/sendsigs.omit.d \
         /var/run/ganesha /var/log/ganesha /run/dbus /run/rpcbind

for pair in "/etc/webmin:etc_webmin" "/var/spool/cron/crontabs:cron_tabs" "/etc/samba:etc_samba" "/var/lib/samba:var_lib_samba" "/etc/ssh:etc_ssh" "/root/.ssh:root_ssh" "/etc/ganesha:etc_ganesha"; do
    sys="${pair%%:*}"; sub="${pair##*:}"
    if [ -d "$sys" ] && [ ! -L "$sys" ]; then
        [ -z "$(ls -A "$P/$sub")" ] && cp -a "$sys/." "$P/$sub/" 2>/dev/null || true
        rm -rf "$sys"
    fi
    ln -sfn "$P/$sub" "$sys"
done

chmod 1730 "$P/cron_tabs" && chown root:crontab "$P/cron_tabs"
[ -f "$P/cron_tabs/root" ] && chown root:crontab "$P/cron_tabs/root" && chmod 600 "$P/cron_tabs/root"
chmod 700 "$P/root_ssh" && ssh-keygen -A >/dev/null 2>&1 || true

# 2. Конфиги SSH, FTP, Samba и NFS
sed -i 's/^#*PermitRootLogin.*/PermitRootLogin yes/; s/^#*PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config
grep -q "^PermitRootLogin" /etc/ssh/sshd_config || echo "PermitRootLogin yes" >> /etc/ssh/sshd_config
[ -f /etc/ftpusers ] && sed -i '/^root$/d' /etc/ftpusers

if [ ! -f "$P/etc_ftp/vsftpd.conf" ]; then
    printf "listen=YES\nlisten_ipv6=NO\nanonymous_enable=NO\nlocal_enable=YES\nwrite_enable=YES\nlocal_umask=022\nlocal_root=/\ndirmessage_enable=YES\nuse_localtime=YES\nxferlog_enable=YES\nconnect_from_port_20=YES\nchroot_local_user=NO\nsecure_chroot_dir=/var/run/vsftpd/empty\npam_service_name=vsftpd\npasv_enable=YES\npasv_min_port=21100\npasv_max_port=21110\n" > "$P/etc_ftp/vsftpd.conf"
fi
ln -sf "$P/etc_ftp/vsftpd.conf" /etc/vsftpd.conf

if [ ! -f "$P/etc_samba/smb.conf" ] || ! grep -q "\[media\]" "$P/etc_samba/smb.conf"; then
    printf "[global]\n   workgroup = WORKGROUP\n   server string = Home Assistant Samba (%%v)\n   security = user\n   map to guest = Bad User\n   guest account = nobody\n   dns proxy = no\n   log file = /var/log/samba/log.%%m\n   max log size = 1000\n   server role = standalone server\n   passdb backend = tdbsam\n   obey pam restrictions = yes\n   unix password sync = yes\n   pam password change = yes\n" > "$P/etc_samba/smb.conf"
    for s in media share; do
        printf "\n[%s]\n   path = /%s\n   browseable = yes\n   read only = no\n   guest ok = yes\n   force user = root\n   create mask = 0775\n   directory mask = 0775\n" "$s" "$s" >> "$P/etc_samba/smb.conf"
    done
    for s in config addons backup ssl; do
        printf "\n[%s]\n   path = /%s\n   browseable = yes\n   read only = no\n   guest ok = no\n   valid users = root\n   force user = root\n   create mask = 0775\n   directory mask = 0775\n" "$s" "$s" >> "$P/etc_samba/smb.conf"
    done
fi

# Генерация ganesha.conf из настроек аддона (если задан список nfs_exports) или создание шаблона
if bashio::config.has_value 'nfs_exports'; then
    printf "NFS_Core_Param {\n    mount_path_pseudo = true;\n    Enable_NLM = false;\n    Enable_RQUOTA = false;\n    Enable_DBUS = false;\n    Protocols = 3, 4;\n    allow_set_io_flusher_fail = true;\n}\n" > "$P/etc_ganesha/ganesha.conf"
    id=1
    for export_item in $(bashio::config 'nfs_exports|keys'); do
        EXP_PATH=$(bashio::config "nfs_exports[${export_item}].path")
        EXP_PSEUDO=$(bashio::config "nfs_exports[${export_item}].pseudo")
        EXP_ACCESS=$(bashio::config "nfs_exports[${export_item}].access_type" "RW")
        EXP_CLIENTS=$(bashio::config "nfs_exports[${export_item}].clients" "*")

        mkdir -p "$EXP_PATH"
        printf "\nEXPORT {\n    Export_Id = %d;\n    Path = %s;\n    Pseudo = %s;\n    Protocols = 3, 4;\n    Access_Type = %s;\n    Squash = No_Root_Squash;\n    SecType = sys;\n    Disable_ACL = true;\n    Transports = TCP, UDP;\n    FSAL { Name = VFS; }\n    CLIENT { Clients = %s; Access_Type = %s; Squash = No_Root_Squash; }\n}\n" \
               "$id" "$EXP_PATH" "$EXP_PSEUDO" "$EXP_ACCESS" "$EXP_CLIENTS" "$EXP_ACCESS" >> "$P/etc_ganesha/ganesha.conf"
        id=$((id+1))
    done
elif [ ! -f "$P/etc_ganesha/ganesha.conf" ]; then
    printf "NFS_Core_Param {\n    mount_path_pseudo = true;\n    Enable_NLM = false;\n    Enable_RQUOTA = false;\n    Enable_DBUS = false;\n    Protocols = 3, 4;\n    allow_set_io_flusher_fail = true;\n}\n" > "$P/etc_ganesha/ganesha.conf"
    id=1
    for s in media share; do
        mkdir -p "/$s"
        printf "\nEXPORT {\n    Export_Id = %d;\n    Path = /%s;\n    Pseudo = /%s;\n    Protocols = 3, 4;\n    Access_Type = RW;\n    Squash = No_Root_Squash;\n    SecType = sys;\n    Disable_ACL = true;\n    Transports = TCP, UDP;\n    FSAL { Name = VFS; }\n    CLIENT { Clients = *; Access_Type = RW; Squash = No_Root_Squash; }\n}\n" "$id" "$s" "$s" >> "$P/etc_ganesha/ganesha.conf"
        id=$((id+1))
    done
fi


# Исправляем старую сохранённую конфигурацию, если у EXPORT отсутствует закрывающая скобка.
if [ -f "$P/etc_ganesha/ganesha.conf" ] && grep -q '^[[:space:]]*EXPORT[[:space:]]*{' "$P/etc_ganesha/ganesha.conf"; then
    LAST_CONFIG_LINE=$(awk 'NF { line=$0 } END { print line }' "$P/etc_ganesha/ganesha.conf")
    if [ "$LAST_CONFIG_LINE" != "}" ]; then
        printf '\n}\n' >> "$P/etc_ganesha/ganesha.conf"
        bashio::log.warning "В ganesha.conf добавлена отсутствовавшая закрывающая скобка EXPORT."
    fi
fi


# 3. Пароль root и настройка Webmin (с сохранением 2FA TOTP)
PASS=$(bashio::config 'password')
echo "root:${PASS}" | chpasswd
printf "%s\n%s\n" "$PASS" "$PASS" | smbpasswd -a -s root >/dev/null 2>&1 || true
grep -q "^root:" /etc/webmin/miniserv.users 2>/dev/null || printf "root:x:0\n" > /etc/webmin/miniserv.users
chmod 600 /etc/webmin/miniserv.users
printf "root: *\n" > /etc/webmin/webmin.acl && chmod 600 /etc/webmin/webmin.acl

sed -i '/^\(referers_none\|relative_redir\|webprefix\|webprefixnoredir\)=/d' /etc/webmin/config
echo "referers_none=1" >> /etc/webmin/config
sed -i '/^\(nofork\|no_pam\|userfile\|cookiepath\|cookie_same_site\|xframe_options\|trust_real_ip\|ssl_redirect\|session\|always_auth_user\|anonymous\|remoteuser\|userfile_remote\|allow\|websockets\|ssl\|keyfile\|certfile\)=/d' /etc/webmin/miniserv.conf
printf "nofork=1\nuserfile=/etc/webmin/miniserv.users\nsession=1\nwebsockets=1\n" >> /etc/webmin/miniserv.conf

if bashio::config.true 'ssl'; then
    CERT="/ssl/$(bashio::config 'certfile')"; KEY="/ssl/$(bashio::config 'keyfile')"
    echo "ssl=1" >> /etc/webmin/miniserv.conf
    [ -f "$CERT" ] && [ -f "$KEY" ] && printf "keyfile=%s\ncertfile=%s\n" "$KEY" "$CERT" >> /etc/webmin/miniserv.conf
else
    echo "ssl=0" >> /etc/webmin/miniserv.conf
fi

# 4. Запуск служб по параметрам из config.yaml
if bashio::config.true 'enable_cron'; then
    bashio::log.info "Запуск Cron..."
    service cron start
else
    bashio::log.info "Cron отключен в настройках."
fi

if bashio::config.true 'enable_samba'; then
    bashio::log.info "Запуск Samba (SMB)..."
    service smbd start || smbd -D
    service nmbd start || nmbd -D
else
    bashio::log.info "Samba отключена в настройках."
fi

if bashio::config.true 'enable_ssh'; then
    bashio::log.info "Запуск SSH..."
    service ssh start || /usr/sbin/sshd
else
    bashio::log.info "SSH отключен в настройках."
fi

if bashio::config.true 'enable_ftp'; then
    bashio::log.info "Запуск FTP (vsftpd)..."
    service vsftpd start || /usr/sbin/vsftpd /etc/vsftpd.conf &
else
    bashio::log.info "FTP отключен в настройках."
fi

if bashio::config.true 'enable_nfs'; then
    bashio::log.info "Подготовка NFS (Ganesha)..."
    rm -f /run/dbus/pid /var/run/ganesha.pid /run/ganesha/ganesha.pid
    dbus-daemon --system --fork 2>/dev/null || true

    if service rpcbind start; then
        bashio::log.info "rpcbind запущен."
    elif /sbin/rpcbind -w; then
        bashio::log.info "rpcbind запущен резервной командой."
    else
        bashio::log.warning "Не удалось запустить rpcbind; NFS может быть недоступен."
    fi

    # Проверяем конфигурацию заранее, чтобы ошибка NFS не скрывала запуск Webmin.
    if /usr/bin/ganesha.nfsd -t -f /etc/ganesha/ganesha.conf >> /var/log/ganesha/ganesha.log 2>&1; then
        bashio::log.info "Конфигурация Ganesha проверена; запускаю NFS в фоне."
        /usr/bin/ganesha.nfsd -F -f /etc/ganesha/ganesha.conf -L /var/log/ganesha/ganesha.log >> /var/log/ganesha/ganesha-startup.log 2>&1 &
        GANESHA_PID=$!
        sleep 2
        if kill -0 "$GANESHA_PID" 2>/dev/null; then
            bashio::log.info "Ganesha запущен (PID $GANESHA_PID)."
        else
            bashio::log.error "Ganesha завершился при запуске. Проверьте /var/log/ganesha/ganesha.log и ganesha-startup.log."
        fi
    else
        bashio::log.error "Конфигурация Ganesha некорректна; NFS пропущен, Webmin продолжит запуск. Проверьте /var/log/ganesha/ganesha.log."
    fi
else
    bashio::log.info "NFS отключен в настройках."
fi

bashio::log.info "Запуск Webmin..."
exec /usr/share/webmin/miniserv.pl /etc/webmin/miniserv.conf
