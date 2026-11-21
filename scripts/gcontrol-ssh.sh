#!/bin/sh
# [PXLABS] Let G-Control (Windows) log in to the WSL ground station like it does to the relay.
#  - Adds sshd listener 127.0.0.1:2200 (Windows gets no answer from WSL :22; :22 stays for cluster mode).
#  - Allows PASSWORD login for user pxlabs, but ONLY from 127.0.0.1 (this laptop).
#    Root stays key-only (from="127.0.0.1"); everyone else stays key-only.
set -e
F=/etc/ssh/sshd_config.d/10-pxlabs-wfb-cluster.conf
cp "$F" "$F.bak"
cat >> "$F" <<'X'

# [PXLABS] G-Control "Relay SSH" -> 127.0.0.1:2200, user pxlabs, password (pxlabs_cli runs sudo -S).
ListenAddress 127.0.0.1:2200
Match User pxlabs Address 127.0.0.1
    PasswordAuthentication yes
X
sshd -t || { cp "$F.bak" "$F"; echo "sshd config invalid - restored"; exit 1; }
systemctl restart ssh.service
ss -lnt | grep -E '127.0.0.1:(22|2200) '
echo "OK - set G-Control Relay SSH to 127.0.0.1 port 2200 user pxlabs"
