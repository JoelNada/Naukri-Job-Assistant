#!/usr/bin/env bash
# Installs the package on a clean Debian, starts the app both ways and saves a picture of the window. Used by CI.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get update -qq
apt-get install -y -qq "/in/naukri-job-assistant_$(dpkg --print-architecture).deb" > /dev/null
apt-get install -y -qq xvfb openbox xdotool imagemagick > /dev/null

useradd --create-home tester
cat > /home/tester/try.sh <<'END'
set -euo pipefail
app=/opt/naukri-job-assistant/NaukriJobAssistant
"$app" --scheduled
export DISPLAY=:9
Xvfb :9 -screen 0 1366x768x24 > /dev/null 2>&1 &
sleep 2
openbox > /dev/null 2>&1 &
"$app" > app.log 2>&1 &
pid=$!
sleep 25
import -window root window.png
if ! kill -0 "$pid" || ! xdotool search --name "Naukri Job Assistant"; then
    cat app.log
    exit 1
fi
kill "$pid"
END
status=0
su tester -c "cd ~ && bash try.sh" || status=$?
cp /home/tester/window.png "/out/debian-$1.png" || true
exit "$status"
