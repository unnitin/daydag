#!/bin/zsh
# Install (or remove) the launchd job behind the end-of-day cost DM
# (scripts/day-cost.sh). It reuses "DayDAG Morning.app" and its privacy grant, so install the
# morning first (scripts/install-morning.sh); this adds only a gate and a plist,
# and asks macOS for nothing new. The plist is written with THIS machine's
# paths, so no local path is committed (the repo is public).
#
#   scripts/install-day-cost.sh            # install or update, load, and probe
#   scripts/install-day-cost.sh --remove   # unload and delete
set -eu
REPO="${0:A:h:h}"
LABEL="com.daydag.day-cost"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
TARGET="gui/$(id -u)"
STATE="$HOME/.local/state/daydag"
GATE="$STATE/day-cost-gate.sh"
APP="$STATE/DayDAG Morning.app"

launchctl bootout "$TARGET/$LABEL" 2>/dev/null || true
if [[ "${1:-}" == "--remove" ]]; then
  rm -f "$PLIST" "$GATE"
  echo "removed $LABEL (the morning app and its job are untouched)"
  exit 0
fi
if [[ ! -x "$APP/Contents/MacOS/daydag-morning" || ! -f "$STATE/morning.env" ]]; then
  echo "no $APP yet - run scripts/install-morning.sh first; this job borrows its grant" >&2
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents" "$STATE/runs"
cp "$REPO/scripts/day-cost-gate.sh" "$GATE"
chmod +x "$GATE"

# Every day, hourly, 20:07 to 23:07: his own sessions run on weekends too.
slots=""
for hour in 20 21 22 23; do
  slots+="    <dict><key>Hour</key><integer>$hour</integer><key>Minute</key><integer>7</integer></dict>
"
done
cat >"$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>/bin/zsh</string><string>$GATE</string></array>
  <key>WorkingDirectory</key><string>$STATE</string>
  <key>StartCalendarInterval</key>
  <array>
$slots  </array>
  <key>StandardOutPath</key><string>$STATE/runs/launchd.log</string>
  <key>StandardErrorPath</key><string>$STATE/runs/launchd.log</string>
</dict>
</plist>
PLIST
plutil -lint "$PLIST" >/dev/null
launchctl bootstrap "$TARGET" "$PLIST"
echo "installed $LABEL: daily 20:07-23:07 hourly -> $GATE -> $APP -> $REPO/scripts/morning.sh --day-cost (headless; one DM a day with what DayDAG's Claude sessions used, at API prices)"

echo "today so far (nothing posted):"
DAYDAG_POST=no zsh "$REPO/scripts/day-cost.sh" && tail -n 6 "$STATE/runs/day-cost-$(date +%F).log" | sed 's/^/  /'
DAYDAG_GATE_DRY=1 DAYDAG_GATE_NOW=2107 zsh "$GATE"
