#!/usr/bin/env bash
# [PXLABS] Copy the live WSL ground-station files listed in System_files_list.txt
# into System_files/ (mirror of /). Run as root: sudo scripts/system_files_sync.sh
#
# Deliberately does NOT commit, tag or push. Review with `git diff` and commit by
# hand. (Relay_Station_Pxlabs ran an auto-commit timer that once recorded a wiped
# [cluster] block as a normal change — see system_relay.md §6.)
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
dest="$repo_root/System_files"
list="$repo_root/System_files_list.txt"
mkdir -p "$dest"
# Keys are included (private repository; see .gitignore). Permissions are kept (-p),
# so restored keys stay 600.
rsync -rlptD --relative --ignore-missing-args --files-from="$list" / "$dest"
chown -R "$(stat -c %u:%g "$repo_root")" "$dest"   # repo owner; install restores root ownership
echo "Synced $(wc -l < "$list") paths into $dest"
git -C "$repo_root" status --short -- System_files
