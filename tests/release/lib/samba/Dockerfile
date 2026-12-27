# The management folder: a Windows share (SMB 3) "otr" for the user "otr", password Share-1234.
FROM debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends samba && rm -rf /var/lib/apt/lists/*
RUN useradd -M otr && printf 'Share-1234\nShare-1234\n' | smbpasswd -s -a otr \
 && printf '%s\n' '[global]' 'server min protocol = SMB3_00' 'log level = 1' '[otr]' 'path = /share' 'valid users = otr' 'read only = no' 'force user = root' > /etc/samba/smb.conf
CMD ["smbd", "-F", "--no-process-group", "--debug-stdout"]
