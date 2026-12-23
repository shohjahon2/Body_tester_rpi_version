#!/bin/bash
# Kiosk brauzeri. Yopilib qolsa (Alt+F4, Ctrl+W, xato) 2 soniyada qayta
# ochiladi. Faqat admin paneldagi "Kiosk'dan chiqish" to'xtatadi — u
# $XDG_RUNTIME_DIR/bodytester-admin-exit belgisini qo'yadi.
PROFILE="$HOME/.config/bodytester-kiosk"
FLAG="${XDG_RUNTIME_DIR:-/tmp}/bodytester-admin-exit"

exec 9>"${XDG_RUNTIME_DIR:-/tmp}/bodytester-kiosk.lock"
flock -n 9 || exit 0          # kiosk allaqachon ochiq

for i in $(seq 1 180); do
  curl -s -m 1 -o /dev/null http://localhost:3000 && break
  sleep 1
done

# Har ishga tushishdan oldin: parol saqlash o'chiq (admin paroli brauzerda
# qolmasin — 2026-12-16 da avtomatik to'ldirilgani aniqlandi), saqlangan
# parollar o'chiriladi, avariyadan keyingi "tiklash" oynasi chiqmaydi.
prepare_profile() {
  mkdir -p "$PROFILE/Default"
  rm -f "$PROFILE/Default/Login Data" "$PROFILE/Default/Login Data-journal" \
        "$PROFILE/Default/Login Data For Account" "$PROFILE/Default/Login Data For Account-journal"
  python3 - "$PROFILE/Default/Preferences" <<'PY'
import json, sys
path = sys.argv[1]
try:
    prefs = json.load(open(path))
except (OSError, ValueError):
    prefs = {}
prefs["credentials_enable_service"] = False
prefs.setdefault("profile", {})["password_manager_enabled"] = False
prefs["profile"]["exit_type"] = "Normal"
prefs.setdefault("autofill", {})["profile_enabled"] = False
json.dump(prefs, open(path, "w"))
PY
}

# Ovoz: asosiy chiqish (kalonka) maksimal balandlikda
wpctl set-mute @DEFAULT_AUDIO_SINK@ 0 2>/dev/null || true
wpctl set-volume @DEFAULT_AUDIO_SINK@ 1.0 2>/dev/null || true

while [ ! -f "$FLAG" ]; do
  prepare_profile
  /usr/bin/chromium --kiosk --password-store=basic --noerrdialogs --disable-session-crashed-bubble \
    --disable-features=WebRtcPipeWireCamera,Translate --use-fake-ui-for-media-stream \
    --disable-pinch --overscroll-history-navigation=0 --autoplay-policy=no-user-gesture-required \
    --remote-debugging-port=9222 --user-data-dir="$PROFILE" \
    http://localhost:3000 9>&-
  sleep 2
done
