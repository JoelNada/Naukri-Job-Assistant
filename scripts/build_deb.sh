#!/usr/bin/env bash
# Builds dist_installer/naukri-job-assistant_<arch>.deb for ChromeOS (Linux development environment) and Debian or Ubuntu.
# Build on the oldest system you support: the result does not run on older ones.
set -euo pipefail
cd "$(dirname "$0")/.."

version=$(tr -d '[:space:]' < VERSION)
arch=$(dpkg --print-architecture)
root=build/deb
app=$root/opt/naukri-job-assistant

if [ "$arch" = arm64 ]; then
    # Qt for ARM still asks for a library that only Debian 11 had. Installed here, it becomes part of the app.
    webp=libwebp6_0.6.1-2.1+deb11u2_arm64.deb
    # Debian moves old releases to its archive, so look there too.
    curl -fsSLo "/tmp/$webp" "https://deb.debian.org/debian/pool/main/libw/libwebp/$webp" ||
        curl -fsSLo "/tmp/$webp" "https://archive.debian.org/debian/pool/main/libw/libwebp/$webp"
    echo "edeb260e528fecae77457a63a468e55837a98079fdd7f1e20e9813c358f8c755  /tmp/$webp" | sha256sum --check --quiet
    sudo apt-get install -y "/tmp/$webp" libopus0 libevent-2.1-7 libminizip1 libpulse0
fi

python -m PyInstaller --noconfirm --clean build_exe.spec

rm -rf "$root"
mkdir -p "$app" "$root/DEBIAN" "$root/usr/share/applications" "$root/usr/share/icons/hicolor/512x512/apps" dist_installer
cp -a dist/NaukriJobAssistant/. "$app/"

# Debian's graphics drivers need Debian's own copies of these. Older copies inside the app stop the window opening.
for name in libstdc++ libgcc_s libz libzstd libexpat libelf libdrm libgbm libxshmfence libwayland-client libX11 libX11-xcb \
    libXext libXfixes libXxf86vm libXau libXdmcp libbsd libmd libxcb libxcb-dri2 libxcb-dri3 libxcb-glx libxcb-present \
    libxcb-randr libxcb-shm libxcb-sync libxcb-xfixes; do
    rm -f "$app/_internal/$name".so.*
done

cp assets/app_icon.png "$root/usr/share/icons/hicolor/512x512/apps/naukri-job-assistant.png"

cat > "$root/usr/share/applications/naukri-job-assistant.desktop" <<END
[Desktop Entry]
Type=Application
Name=Naukri Job Assistant
Comment=Finds jobs on Naukri that match your resume and applies for you
Exec=/opt/naukri-job-assistant/NaukriJobAssistant
Icon=naukri-job-assistant
Categories=Office;
Terminal=false
END

# The library names are what Qt needs from the system. Debian 13 renamed some, so those have two names.
cat > "$root/DEBIAN/control" <<END
Package: naukri-job-assistant
Version: $version
Architecture: $arch
Maintainer: Naukri Job Assistant contributors <noreply@github.com>
Homepage: https://github.com/JoelNada/Naukri-Job-Assistant
Installed-Size: $(du -sk "$app" | cut -f1)
Section: misc
Priority: optional
Depends: chromium | google-chrome-stable | chromium-browser, libc6 (>= 2.35), libegl1, libgl1, libopengl0, libdbus-1-3, libfontconfig1, libstdc++6, zlib1g, libexpat1, libdrm2, libgbm1, libx11-6, libx11-xcb1, libxext6, libxfixes3, libnss3, libasound2 | libasound2t64, libxkbcommon-x11-0, libxkbfile1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xinerama0, libxcomposite1, libxdamage1, libxrandr2, libxtst6
Recommends: gnome-keyring, fonts-liberation
Description: Finds jobs on Naukri and applies for you
 Searches Naukri, checks each job against your resume, answers the screening
 questions and applies within the daily limit you set.
END

# Switch off the daily run of everyone who used it before the program is removed.
cat > "$root/DEBIAN/prerm" <<'END'
#!/bin/sh
set -e
if [ "$1" = remove ]; then
    for home in /home/*; do
        units="$home/.config/systemd/user"
        rm -f "$units/naukri-job-assistant.timer" "$units/naukri-job-assistant.service" \
            "$units/timers.target.wants/naukri-job-assistant.timer"
    done
fi
END
chmod 755 "$root/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "$root" "dist_installer/naukri-job-assistant_$arch.deb"
