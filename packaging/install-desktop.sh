#!/bin/sh
# Install only for the current desktop user. The CLI archive needs no installation.
set -eu
cd -P -- "$(dirname -- "$0")"
sha256sum --check contextdock-linux-x86_64.sha256
base=${XDG_DATA_HOME:-"$HOME/.local/share"}
case "$base" in
    /*) ;;
    *) echo "Use an absolute XDG_DATA_HOME." >&2; exit 1 ;;
esac
# Reject Desktop Entry control characters, expansion and field codes.
case "$base" in
    *[[:cntrl:]]*|*'%'*|*'"'*|*'\'*|*'$'*|*'`'*) echo "Unsupported desktop path." >&2; exit 1 ;;
esac
target="$base/contextdock"
apps="$base/applications"
icons="$base/icons/hicolor/512x512/apps"
mkdir -p "$target" "$apps" "$icons"
install -m 755 contextdock-linux-x86_64 "$target/contextdock.new"
mv -f "$target/contextdock.new" "$target/contextdock"
install -m 644 LICENSES.txt "$target/LICENSES.txt"
install -m 644 contextdock.png "$icons/org.contextdock.ContextDock.png"
cat > "$apps/org.contextdock.ContextDock.desktop" <<ENTRY
[Desktop Entry]
Type=Application
Name=ContextDock
Exec="$target/contextdock"
Icon=org.contextdock.ContextDock
StartupWMClass=Contextdock
Terminal=false
Categories=Office;Utility;
ENTRY
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$apps"
fi
printf 'Installed ContextDock for this user in %s\n' "$target"
