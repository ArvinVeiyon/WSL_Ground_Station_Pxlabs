#!/usr/bin/env bash
# [PXLABS] WSL2 ground station installer — system_wsl_gs.md §6 (prebuilt path) and §7.
#
#   sudo scripts/install_wsl_gs.sh            install / re-install (idempotent)
#   sudo scripts/install_wsl_gs.sh --check    read-only: compare live system with this repo
#
# Does NOT: build from source (§6.2-§6.4), configure Windows (§5), attach the adapter,
# or enable a WFB mode (operator chooses: wfb-rlyctl use-standalone | use-cluster).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SF="$REPO/System_files"
LIST="$REPO/System_files_list.txt"
PRE="$REPO/prebuilt"
KREL_BUILT="6.6.87.2-microsoft-standard-WSL2"
KO_SRC="$PRE/88XXau_wfb-$KREL_BUILT.ko"
KO_DST="/lib/modules/$(uname -r)/extra/88XXau_wfb.ko"
DEB="$PRE/wfb-ng_25.4.27.73344-0~noble_amd64.deb"
DEB_VER="25.4.27.73344-0~noble"
ROUTER="$PRE/mavlink-routerd-v4"
GS_USER="pxlabs"

MODE="${1:-install}"
[ "$(id -u)" -eq 0 ] || { echo "ERROR: run as root (sudo)"; exit 1; }

fail=0
ok()   { printf '  OK    %s\n' "$*"; }
bad()  { printf '  DIFF  %s\n' "$*"; fail=1; }

# Git keeps only the executable bit, so modes are fixed here, not taken from the checkout
# (a fresh clone would otherwise install the keys world-readable).
mode_of() {
  case "$1" in
    etc/gs.key|root/.ssh/authorized_keys|home/*/.ssh/*_ed25519) echo 600 ;;
    usr/local/sbin/*) echo 755 ;;
    *) echo 644 ;;
  esac
}

owner_of() {   # target path -> owner for installed file
  case "$1" in /home/$GS_USER/*) echo "$GS_USER:$GS_USER" ;; *) echo "root:root" ;; esac
}

check() {
  echo "== files ($(grep -c . "$LIST") paths)"
  while read -r rel; do
    [ -n "$rel" ] || continue
    src="$SF/$rel"; dst="/$rel"
    if [ ! -e "$dst" ]; then bad "missing  $dst"
    elif ! cmp -s "$src" "$dst"; then bad "content  $dst"
    elif [ "$(mode_of "$rel")" != "$(stat -c %a "$dst")" ]; then bad "mode $(stat -c %a "$dst") (expected $(mode_of "$rel"))  $dst"
    else ok "$dst"; fi
  done < "$LIST"
  echo "== driver / package / services"
  if [ "$(uname -r)" = "$KREL_BUILT" ]; then
    cmp -s "$KO_SRC" "$KO_DST" && ok "88XXau_wfb.ko matches prebuilt" || bad "88XXau_wfb.ko differs or missing"
  else bad "kernel $(uname -r) != prebuilt $KREL_BUILT — rebuild driver (§6.2-6.3)"; fi
  [ "$(dpkg-query -W -f='${Version}' wfb-ng 2>/dev/null)" = "$DEB_VER" ] && ok "wfb-ng $DEB_VER" || bad "wfb-ng version"
  cmp -s "$ROUTER" /usr/bin/mavlink-routerd && ok "mavlink-routerd v4 matches prebuilt" || bad "mavlink-routerd differs or missing"
  systemctl is-active mavlink.router.service >/dev/null && ok "mavlink.router active" || bad "mavlink.router inactive"
  [ "$(stat -c %a /root)" = "700" ] && ok "/root mode 700" || bad "/root mode $(stat -c %a /root)"
  systemctl is-enabled ssh.socket >/dev/null 2>&1 && bad "ssh.socket enabled" || ok "ssh.socket disabled"
  systemctl is-active ssh.service >/dev/null && ok "ssh.service active" || bad "ssh.service inactive"
  systemctl is-enabled pxlabs-companion-ssh-fwd.service >/dev/null 2>&1 && ok "pxlabs-companion-ssh-fwd enabled" || bad "pxlabs-companion-ssh-fwd not enabled"
  ss -lnt | grep -qE '0\.0\.0\.0:22 |\[::\]:22 ' && bad "sshd listening on a wildcard address" || ok "sshd loopback only"
  echo "== WFB mode: standalone=$(systemctl is-active wifibroadcast@gs) cluster=$(systemctl is-active wifibroadcast-cluster@gs)"
  [ $fail -eq 0 ] && echo "RESULT: live system matches repository" || echo "RESULT: differences found"
  return $fail
}

install_all() {
  echo "== packages"
  apt-get install -y -q openssh-server socat rsync iw usbutils
  if [ "$(dpkg-query -W -f='${Version}' wfb-ng 2>/dev/null)" != "$DEB_VER" ]; then
    apt-get install -y -q "$DEB"
  fi
  (cd "$PRE" && sha256sum -c --quiet SHA256SUMS)

  echo "== driver"
  if [ "$(uname -r)" = "$KREL_BUILT" ]; then
    install -D -m 644 "$KO_SRC" "$KO_DST" && depmod -a
  else
    echo "  SKIP  kernel $(uname -r) != $KREL_BUILT — build the driver per §6.2-6.3"
  fi

  install -m 755 "$ROUTER" /usr/bin/mavlink-routerd

  echo "== files"
  while read -r rel; do
    [ -n "$rel" ] || continue
    install -D -m "$(mode_of "$rel")" -o "$(owner_of "/$rel" | cut -d: -f1)" \
            -g "$(owner_of "/$rel" | cut -d: -f2)" "$SF/$rel" "/$rel"
    echo "  installed /$rel"
  done < "$LIST"
  chmod 700 /root /root/.ssh /home/$GS_USER/.ssh

  echo "== services"
  sshd -t
  systemctl disable --now ssh.socket 2>/dev/null || true
  systemctl enable ssh.service && systemctl restart ssh.service
  systemctl daemon-reload
  systemctl enable --now pxlabs-companion-ssh-fwd.service
  systemctl enable --now mavlink.router.service
  modprobe 88XXau_wfb 2>/dev/null || true
  echo
  check || true
  echo
  echo "Next: attach the adapter (§5.2.3), then: sudo wfb-rlyctl use-standalone | use-cluster"
}

case "$MODE" in
  --check) check ;;
  install) install_all ;;
  *) echo "usage: sudo $0 [--check]"; exit 2 ;;
esac
