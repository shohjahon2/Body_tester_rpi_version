#!/bin/bash
# Bir martalik o'rnatish: Pi yonishi bilan Bodytester ishga tushadigan qiladi.
#   deploy/install.sh
# (sudo kerak emas; autologin lightdm'da allaqachon yoqilgan bo'lishi kerak)
set -e
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
REPO="$(dirname "$DIR")"

chmod +x "$DIR"/*.sh
mkdir -p ~/.config/systemd/user ~/.config/autostart
cp "$DIR"/systemd/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable bodytester-backend.service bodytester-frontend.service

sed "s#/home/cm5/repos/Body_tester_rpi_version#$REPO#" "$DIR/bodytester-autostart.desktop" \
  > ~/.config/autostart/bodytester.desktop

# Ish stolidagi yorliq va eski yo'l shu skriptga ishora qilsin
mkdir -p ~/bodytester-tools
ln -sf "$DIR/start-bodytester.sh" ~/bodytester-tools/start-bodytester.sh
ln -sf "$DIR/kiosk.sh" ~/bodytester-tools/kiosk.sh

if [ ! -f "$REPO/build/index.html" ]; then
  echo "Frontend build yo'q — yig'ilmoqda (bir necha daqiqa)..."
  (cd "$REPO" && GENERATE_SOURCEMAP=false npm run build)
fi
grep -q "^autologin-user=$USER" /etc/lightdm/lightdm.conf 2>/dev/null \
  || echo "DIQQAT: lightdm autologin yoqilmagan — sudo raspi-config > System > Boot/Auto login"
echo "Tayyor. Frontend kodini o'zgartirgandan keyin: GENERATE_SOURCEMAP=false npm run build"
