#!/bin/bash
# [PXLABS] install pxlabs-wfb-wifi on the companion (run with sudo from this directory).
# Captures WFB_ALL_NICS from the CURRENT /etc/default/wifibroadcast — run while in full-wfb mode.
set -e
cd "$(dirname "$0")"
install -m 755 pxlabs-wfb-wifi /usr/local/sbin/pxlabs-wfb-wifi
install -m 644 pxlabs-wfb-wifi-guard.service /etc/systemd/system/
mkdir -p /etc/pxlabs; chmod 755 /etc/pxlabs
if [ ! -f /etc/pxlabs/wfb-wifi.conf ]; then
  NICS=$(sed -n 's/^WFB_NICS="\(.*\)"/\1/p' /etc/default/wifibroadcast | tail -1)
  cat > /etc/pxlabs/wfb-wifi.conf <<EOC
# [PXLABS] pxlabs-wfb-wifi settings
WFB_UNIT=wifibroadcast@drone
# every adapter WFB owns in full-wfb mode (first = TX); only these may become Wi-Fi
WFB_ALL_NICS="$NICS"
CONFIRM_TIMEOUT=60
EOC
  chmod 644 /etc/pxlabs/wfb-wifi.conf
fi
[ -e /etc/default/wifibroadcast.bak-pxlabs-wfb-wifi-install ] || cp -a /etc/default/wifibroadcast /etc/default/wifibroadcast.bak-pxlabs-wfb-wifi-install
echo 'roz ALL=(root) NOPASSWD: /usr/local/sbin/pxlabs-wfb-wifi' > /tmp/pxlabs-wfb-wifi.sudoers
visudo -cf /tmp/pxlabs-wfb-wifi.sudoers
install -m 440 /tmp/pxlabs-wfb-wifi.sudoers /etc/sudoers.d/pxlabs-wfb-wifi; rm -f /tmp/pxlabs-wfb-wifi.sudoers
systemctl daemon-reload
systemctl enable pxlabs-wfb-wifi-guard.service
echo "installed. WFB_ALL_NICS=$(. /etc/pxlabs/wfb-wifi.conf; echo $WFB_ALL_NICS)"
