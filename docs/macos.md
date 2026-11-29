# Running sphygmo on macOS

## In a terminal

```bash
sphygmo --jsonl ~/measurements.jsonl
```

From a checkout of this repository, `uv run sphygmo --jsonl ~/measurements.jsonl` runs the
current code instead. Ctrl-C stops it.

The terminal app needs Bluetooth permission (System Settings, Privacy & Security, Bluetooth).
macOS asks on the first scan.

## As a background service

A per-user LaunchAgent starts sphygmo at login and restarts it if it exits. It has to be an
agent in your login session; a system-wide LaunchDaemon gets no Bluetooth access.

Tested on macOS 27 with Homebrew Python 3.15 and a visomat cardiovision. Loading the agent
brings up two notices: one that sphygmo may run in the background (manage it under System
Settings, General, Login Items & Extensions), and a Bluetooth permission prompt, which you
have to allow. If your setup behaves differently, please report it in an issue.

This writes the agent file. `launchd` does not expand `~` or `$HOME`, so the shell fills in
the absolute paths:

```bash
mkdir -p ~/Library/LaunchAgents ~/Library/Logs
cat > ~/Library/LaunchAgents/io.github.aeble.sphygmo.plist <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>io.github.aeble.sphygmo</string>
  <key>ProgramArguments</key>
  <array>
    <string>$(command -v sphygmo)</string>
    <string>--jsonl</string>
    <string>$HOME/measurements.jsonl</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/sphygmo.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/sphygmo.log</string>
</dict>
</plist>
PLIST
```

`command -v sphygmo` finds the installed command, for example `~/.local/bin/sphygmo` after
`uv tool install sphygmo`. To run a checkout instead, put the path to its
`.venv/bin/sphygmo` there and run `uv sync` in the checkout first. Pair your device in a
terminal with `sphygmo --pair` before you load the agent; the agent runs without `--pair`.
For [Home Assistant](home-assistant.md), keep the broker password in the login keychain
rather than in the agent file. Store it once; `-w` as the last option asks for it, so it
stays out of the shell history:

```bash
security add-generic-password -a sphygmo -s sphygmo-mqtt -T /usr/bin/security -w
```

Then let a shell fetch it at start, by replacing `ProgramArguments` in the file written
above (adjust the broker URL):

```bash
plutil -replace ProgramArguments -json "[\"/bin/sh\", \"-c\", \"SPHYGMO_MQTT_PASSWORD=\$(/usr/bin/security find-generic-password -s sphygmo-mqtt -w) exec $(command -v sphygmo) --jsonl $HOME/measurements.jsonl --mqtt mqtt://sphygmo@broker:1883\"]" ~/Library/LaunchAgents/io.github.aeble.sphygmo.plist
```

The login keychain is unlocked once you are logged in, so this also works after a restart.
`PYTHONUNBUFFERED` makes each reading show up in the log right away; Python otherwise
buffers output that goes to a file.

Load it, check that it runs, and follow the log:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/io.github.aeble.sphygmo.plist
launchctl print gui/$(id -u)/io.github.aeble.sphygmo | grep state
tail -f ~/Library/Logs/sphygmo.log
```

After an update (`uv tool upgrade sphygmo`, or `uv sync` in a checkout) restart it, or the
old code keeps running:

```bash
launchctl kickstart -k gui/$(id -u)/io.github.aeble.sphygmo
```

Remove it:

```bash
launchctl bootout gui/$(id -u)/io.github.aeble.sphygmo
rm ~/Library/LaunchAgents/io.github.aeble.sphygmo.plist
```

## If Bluetooth fails under launchd

If the permission prompt does not appear, or the log shows Bluetooth errors, there are two
ways out, neither written yet:

- Wrap sphygmo in a small `.app` bundle whose `Info.plist` carries
  `NSBluetoothAlwaysUsageDescription`, and start it as a login item.
- Fall back to a terminal window that opens at login and runs sphygmo.
