#!/bin/sh
# Installs the Orloj widget for the current user (no root needed).
#   ./install.sh            install, add to the app menu and start at login
#   ./install.sh --remove   uninstall
set -e
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
DIR="$DATA/orloj-widget"
APP="$DATA/applications/orloj-widget.desktop"
AUTO="$CONF/autostart/orloj-widget.desktop"

if [ "$1" = "--remove" ]; then
    pkill -f "$DIR/orloj-widget.py" 2>/dev/null || true
    rm -rf "$DIR" "$APP" "$AUTO"
    echo "Orloj widget removed (settings left in $CONF/orloj-widget)."
    exit 0
fi

if ! python3 -c "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk; import cairo" 2>/dev/null; then
    echo "Missing dependencies. Install them with one of:"
    echo "  Debian/Ubuntu/Mint/Pop!_OS:  sudo apt install python3-gi python3-cairo gir1.2-gtk-3.0"
    echo "  Fedora:                      sudo dnf install python3-gobject python3-cairo gtk3"
    echo "  Arch:                        sudo pacman -S python-gobject python-cairo gtk3"
    echo "  openSUSE:                    sudo zypper install python3-gobject python3-cairo typelib-1_0-Gtk-3_0"
    exit 1
fi

SRC="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DIR" "$DATA/applications" "$CONF/autostart"
cp "$SRC/orloj-widget.py" "$SRC/orloj-widget.png" "$SRC/land.json" "$DIR/"
chmod +x "$DIR/orloj-widget.py"

cat > "$APP" <<EOF
[Desktop Entry]
Type=Application
Name=Orloj widget
Name[it]=Orologio di Praga (widget)
Comment=Prague astronomical clock and astrolabe on the desktop
Comment[it]=Orologio astronomico di Praga e astrolabio sul desktop
Exec=python3 $DIR/orloj-widget.py
Icon=$DIR/orloj-widget.png
Categories=Utility;Clock;Education;Astronomy;
Keywords=clock;astronomy;astrolabe;prague;orloj;widget;
EOF
{ grep -v '^Keywords' "$APP"; echo 'X-GNOME-Autostart-Delay=5'; } > "$AUTO"

echo "Installed in $DIR"
echo "It starts at every login; right-click it to change mode, size and options."
nohup python3 "$DIR/orloj-widget.py" >/dev/null 2>&1 &
