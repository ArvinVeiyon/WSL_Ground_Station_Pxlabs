#!/usr/bin/env bash
# [PXLABS] WSL2 ground station installer — system_wsl_gs.md §6 (prebuilt path) and §7.
#
#   sudo scripts/install_wsl_gs.sh            install / re-install (idempotent)
#   sudo scripts/install_wsl_gs.sh --check    read-only: compare live system with this repo
#
# Does NOT: build from source (§6.2-§6.4), configure Windows (§5; the adapter auto-attach is the
# Windows logon task of §5.2.3), or choose a WFB mode (operator: wfb-rlyctl use-standalone | use-cluster).
# It DOES enable the parent wifibroadcast.service, so the mode chosen with wfb-rlyctl starts at boot
# (rev 1.13: without it nothing pulled the cluster unit in after a WSL start).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SF="$REPO/System_files"
LIST="$REPO/System_files_list.txt"
PRE="$REPO/prebuilt"
KREL_BUILT="6.6.87.2-microsoft-standard-WSL2"
KO_SRC="$PRE/88XXau_wfb-$KREL_BUILT.ko"
KO_DST="/lib/modules/$(uname -r)/extra/88XXau_wfb.ko"     # reset at every WSL start
KO_KEEP="/usr/local/lib/pxlabs/88XXau_wfb-$KREL_BUILT.ko"  # persistent copy (§11.16)
DEB="$PRE/wfb-ng_25.4.27.73344-0~noble_amd64.deb"
DEB_VER="25.4.27.73344-0~noble"
ROUTER="$PRE/mavlink-routerd-v4"
# Antenna tracker bridge: code comes from the tracker repository at a fixed tag (§7.8)
TRACKER_REPO="${TRACKER_REPO:-/home/pxlabs/PXLABS_Antenna-Tracker}"
TRACKER_TAG="v1.3.0-test10"
TRACKER_DIR="/home/pxlabs/antenna_tracker"
TRACKER_FILES="relay_bridge/antenna_tracker_bridge.py relay_bridge/pico_ota.py relay_bridge/signal_track.py relay_bridge/aim_mode.py relay_bridge/tracker relay_bridge/tracker_view.py tracker_route.py"
# root reading a repo owned by pxlabs: git refuses without safe.directory
tgit() { git -c safe.directory="$TRACKER_REPO" -C "$TRACKER_REPO" "$@"; }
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
    usr/local/sbin/*|usr/local/bin/*) echo 755 ;;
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
    cmp -s "$KO_SRC" "$KO_KEEP" && ok "persistent $KO_KEEP matches prebuilt" || bad "persistent $KO_KEEP differs or missing"
    cmp -s "$KO_SRC" "$KO_DST" && ok "88XXau_wfb.ko restored in /lib/modules" || bad "88XXau_wfb.ko not in /lib/modules (pxlabs-wfb-driver not run this boot?)"
    lsmod | grep -q '^88XXau_wfb ' && ok "88XXau_wfb loaded" || bad "88XXau_wfb not loaded"
  else bad "kernel $(uname -r) != prebuilt $KREL_BUILT — rebuild driver (§6.2-6.3)"; fi
  [ "$(dpkg-query -W -f='${Version}' wfb-ng 2>/dev/null)" = "$DEB_VER" ] && ok "wfb-ng $DEB_VER" || bad "wfb-ng version"
  cmp -s "$ROUTER" /usr/bin/mavlink-routerd && ok "mavlink-routerd v4 matches prebuilt" || bad "mavlink-routerd differs or missing"
  systemctl is-active mavlink.router.service >/dev/null && ok "mavlink.router active" || bad "mavlink.router inactive"
  [ "$(stat -c %a /root)" = "700" ] && ok "/root mode 700" || bad "/root mode $(stat -c %a /root)"
  systemctl is-enabled ssh.socket >/dev/null 2>&1 && bad "ssh.socket enabled" || ok "ssh.socket disabled"
  systemctl is-enabled pxlabs-wfb-driver.service >/dev/null 2>&1 && ok "pxlabs-wfb-driver enabled" || bad "pxlabs-wfb-driver not enabled"
  # [PXLABS] rev 1.14 — deaf-card watchdog (§7.9, §11.17)
  systemctl is-enabled pxlabs-wfb-watchdog.service >/dev/null 2>&1 && ok "pxlabs-wfb-watchdog enabled" || bad "pxlabs-wfb-watchdog not enabled"
  systemctl is-active pxlabs-wfb-watchdog.service >/dev/null && ok "pxlabs-wfb-watchdog active" || bad "pxlabs-wfb-watchdog inactive"
  [ -e /run/pxlabs-wfb-watchdog.pause ] && bad "watchdog paused (/run/pxlabs-wfb-watchdog.pause)" || ok "watchdog not paused"
  systemctl is-enabled ssh.service >/dev/null 2>&1 && ok "ssh.service enabled" || bad "ssh.service not enabled"
  systemctl is-active ssh.service >/dev/null && ok "ssh.service active" || bad "ssh.service inactive"
  systemctl is-enabled pxlabs-companion-ssh-fwd.service >/dev/null 2>&1 && ok "pxlabs-companion-ssh-fwd enabled" || bad "pxlabs-companion-ssh-fwd not enabled"
  ss -lnt | grep -qE '0\.0\.0\.0:22 |\[::\]:22 ' && bad "sshd listening on a wildcard address" || ok "sshd loopback only"
  # [PXLABS] rev 1.13 — start at boot without operator action (§8.1)
  systemctl is-enabled wifibroadcast.service >/dev/null 2>&1 && ok "wifibroadcast.service (parent) enabled" || bad "wifibroadcast.service not enabled: the WFB mode does not start at boot"
  if systemctl is-enabled wifibroadcast-cluster@gs >/dev/null 2>&1; then
    ip route get 10.5.7.102 2>/dev/null | grep -q 'src 10\.5\.7\.100' && ok "route to CPE610 uses src 10.5.7.100" || bad "route to CPE610 does not use src 10.5.7.100 (§11.8a)"
  fi
  if ls /sys/class/net | grep -q '^wlx00c0cab6db3b$'; then ok "AWUS036ACH attached (wlx00c0cab6db3b)"; else bad "AWUS036ACH not attached (§5.2.3)"; fi
  SCHT=/mnt/c/Windows/System32/schtasks.exe
  if [ -x "$SCHT" ] && "$SCHT" /Query /TN "PXLABS Alfa auto-attach" >/dev/null 2>&1; then ok "Windows task 'PXLABS Alfa auto-attach' present"
  elif [ -x "$SCHT" ] && "$SCHT" /Query >/dev/null 2>&1; then bad "Windows task 'PXLABS Alfa auto-attach' missing (§5.2.3)"
  else echo "  SKIP  Windows interop unavailable: check the auto-attach task from Windows (§5.2.3)"; fi
  echo "== antenna tracker bridge ($TRACKER_TAG)"
  if tgit rev-parse -q --verify "$TRACKER_TAG^{commit}" >/dev/null 2>&1; then
    for f in $TRACKER_FILES; do
      cmp -s <(tgit show "$TRACKER_TAG:$f") "$TRACKER_DIR/$(basename "$f")" \
        && ok "$TRACKER_DIR/$(basename "$f") = $TRACKER_TAG" || bad "$TRACKER_DIR/$(basename "$f") differs from $TRACKER_TAG"
    done
    cmp -s <(tgit show "$TRACKER_TAG:relay_bridge/tracker") /usr/local/bin/tracker \
      && ok "/usr/local/bin/tracker = $TRACKER_TAG" || bad "/usr/local/bin/tracker differs from $TRACKER_TAG"
  else bad "tracker repo $TRACKER_REPO has no tag $TRACKER_TAG"; fi
  systemctl is-active antenna-tracker.service >/dev/null && ok "antenna-tracker active" || bad "antenna-tracker inactive"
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
    install -D -m 644 "$KO_SRC" "$KO_KEEP"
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

  echo "== antenna tracker bridge ($TRACKER_TAG from $TRACKER_REPO)"
  if tgit rev-parse -q --verify "$TRACKER_TAG^{commit}" >/dev/null 2>&1; then
    install -d -o $GS_USER -g $GS_USER "$TRACKER_DIR"
    for f in $TRACKER_FILES; do
      tgit show "$TRACKER_TAG:$f" > "$TRACKER_DIR/$(basename "$f")"
      chown $GS_USER:$GS_USER "$TRACKER_DIR/$(basename "$f")"
    done
    chmod 755 "$TRACKER_DIR/tracker"
    # CLI on PATH = the tag's copy (was a separate System_files copy that went stale, rev 1.10)
    install -m 755 "$TRACKER_DIR/tracker" /usr/local/bin/tracker
    echo "Antenna_Tracker $TRACKER_TAG ($(tgit rev-parse --short "$TRACKER_TAG^{commit}")), installed $(date -u +%FT%TZ)" > "$TRACKER_DIR/VERSION"
    usermod -aG dialout $GS_USER
    echo "  installed $TRACKER_DIR ($TRACKER_TAG)"
  else
    echo "  SKIP  $TRACKER_REPO missing or no tag $TRACKER_TAG — clone git@github.com:ArvinVeiyon/PXLABS_Antenna-Tracker.git (§7.8)"
  fi

  echo "== services"
  install -d -m 755 /run/sshd     # absent until ssh.service has run once this boot; sshd -t needs it
  sshd -t
  systemctl disable --now ssh.socket 2>/dev/null || true
  systemctl enable ssh.service && systemctl restart ssh.service
  systemctl daemon-reload
  systemctl enable --now pxlabs-companion-ssh-fwd.service
  systemctl enable --now pxlabs-wfb-driver.service
  systemctl enable pxlabs-wfb-watchdog.service && systemctl restart pxlabs-wfb-watchdog.service
  systemctl enable --now mavlink.router.service
  systemctl enable wifibroadcast.service     # parent only: pulls in the mode enabled by wfb-rlyctl at boot
  [ -f "$TRACKER_DIR/antenna_tracker_bridge.py" ] && systemctl enable antenna-tracker.service && systemctl restart antenna-tracker.service
  modprobe 88XXau_wfb 2>/dev/null || true
  echo
  check || true
  echo
  echo "Next (once per host): Windows task alfa_autoattach_task.ps1 (§5.2.3); sudo wfb-rlyctl use-standalone | use-cluster"
}

case "$MODE" in
  --check) check ;;
  install) install_all ;;
  *) echo "usage: sudo $0 [--check]"; exit 2 ;;
esac
