#!/bin/bash
# Pi yonganda (autostart) va ish stolidagi "Bodytester" yorlig'idan
# ishga tushadi: backend + frontend servislari, keyin kiosk brauzeri.
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
rm -f "${XDG_RUNTIME_DIR:-/tmp}/bodytester-admin-exit"

systemctl --user start bodytester-backend.service bodytester-frontend.service

wait_port() {  # $1 = url, $2 = soniya
  for i in $(seq 1 "$2"); do
    curl -s -m 1 -o /dev/null "$1" && return 0
    sleep 1
  done
  return 1
}

if ! wait_port http://localhost:8000/docs 90; then
  zenity --error --title="Bodytester" --text="Backend ishga tushmadi.\nLog: ~/bodytester-backend.log" 2>/dev/null
  exit 1
fi
if ! wait_port http://localhost:3000 120; then
  zenity --error --title="Bodytester" --text="Frontend ishga tushmadi.\nLog: ~/bodytester-frontend.log" 2>/dev/null
  exit 1
fi

exec "$DIR/kiosk.sh"
