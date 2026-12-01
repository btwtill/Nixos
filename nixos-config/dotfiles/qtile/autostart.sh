#!/usr/bin/env bash

setxkbmap de
# Plain UI grey as the X background.
xsetroot -solid "#1e1e1e"

# VM: the screen at the touch panel's size (1024x600, the Rive HMI's own size),
# so layouts look like on the Pi. Before homy-shell starts, so the HMI opens at
# that size; Qtile refits it if the screen changes later (config.py,
# refit_hmi). Keep UTM's "Resize display to window size automatically" off, or
# resizing the UTM window changes it again.
if [ "$(hostname)" = "vm" ] && command -v xrandr &>/dev/null; then
  output=$(xrandr | awk '/ connected/ { print $1; exit }')
  xrandr --newmode 1024x600 49.00 1024 1064 1168 1312 600 603 613 624 -hsync +vsync 2>/dev/null   # exists after a Qtile restart
  xrandr --addmode "$output" 1024x600 2>/dev/null
  xrandr --output "$output" --mode 1024x600
fi
# On-screen keyboard service (hidden until an app runs `osk show`)
if command -v osk &>/dev/null; then
  osk daemon &
fi
# Rive HMI (homy-shell → homy-hmi): the whole screen, pinned by the Qtile config.
# Log: ~/.local/state/homy-shell.log
if command -v homy-shell &>/dev/null; then
  mkdir -p ~/.local/state
  homy-shell > ~/.local/state/homy-shell.log 2>&1 &
fi
if command -v picom &>/dev/null; then
  picom &
fi
# VM: the session half of the SPICE agent (clipboard ↔ the Mac). The system
# daemon runs as a service; desktops start this half via XDG autostart, which
# Qtile doesn't do.
if command -v spice-vdagent &>/dev/null; then
  spice-vdagent
fi
# Touch panel: hide the cursor the moment the screen is touched, start hidden,
# and otherwise hide it 0.1 s after the mouse stops (fractions of a second work).
unclutter --timeout 0.1 --hide-on-touch --start-hidden &

