#!/bin/sh
# The steps of scripts/tv-kid-time-emulator.sh, inside its emulator container (#364): run
# there, not on their own. Each check is one line of /out/checks.txt, "ok" or "FAIL".
PKG=app.homeframe.tv
PORT=18531
fails=0
check() {   # check NAME CONDITION-STATUS
  if [ "$2" = 0 ]; then echo "ok    $1" >>/out/checks.txt; else echo "FAIL  $1" >>/out/checks.txt; fails=$((fails + 1)); fi
}
ui() { adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1; adb shell cat /sdcard/ui.xml 2>/dev/null; }
has() { ui | grep -F -q "text=\"$1\""; }
wait_for() {   # wait_for TEXT [SECONDS]
  i=0; while [ "$i" -lt "${2:-30}" ]; do has "$1" && return 0; sleep 1; i=$((i + 1)); done; return 1
}
BOUNDS='s/.*bounds="\[\([0-9]*\),\([0-9]*\)\]\[\([0-9]*\),\([0-9]*\)\]".*/\1 \2 \3 \4/p'
# The center of the first node whose text is TEXT (or, with "where -p", starts with it), as "x y".
where() {
  if [ "$1" = -p ]; then shift; pat="text=\"$1"; else pat="text=\"$1\""; fi
  ui | tr '>' '\n' | grep -F "$pat" | head -n 1 | sed -n "$BOUNDS" | awk '{ print int(($1 + $3) / 2), int(($2 + $4) / 2) }'
}
# The focused node's bounds, "x1 y1 x2 y2" (Compose's focused button may carry no text itself).
focused() { ui | tr '>' '\n' | grep 'focused="true"' | tail -n 1 | sed -n "$BOUNDS"; }
# Whether the node with text TEXT lies inside the focused one.
focus_on() {
  xy="$(where "$1")"; box="$(focused)"
  [ -n "$xy" ] && [ -n "$box" ] && echo "$xy $box" | awk '{ exit !($1 >= $3 && $1 <= $5 && $2 >= $4 && $2 <= $6) }'
}
shot() { adb exec-out screencap -p >"/out/$1.png"; }
key() { for k in "$@"; do adb shell input keyevent "$k"; sleep 0.4; done; }
standin() {   # standin SCENARIO [LANG]
  [ -n "${SPID:-}" ] && kill "$SPID" 2>/dev/null; sleep 0.5
  HF_STANDIN_LANG="${2:-}" python3 /out/tv-standin.py "$PORT" "$1" >"/out/standin-$1${2:+-$2}.log" 2>&1 &
  SPID=$!
  sleep 1
}
fresh() {   # the app again, nothing kept from the step before, on the stand-in now running
  log="$(ls -t /out/standin-*.log | head -n 1)"
  for try in 1 2 3; do
    before=$(grep -c "ws open" "$log")
    adb shell pm clear "$PKG" >/dev/null
    sleep 2
    adb shell appops set "$PKG" GET_USAGE_STATS allow
    adb shell appops set "$PKG" SYSTEM_ALERT_WINDOW "${OVERLAY:-allow}"
    adb shell am start -W -n "$PKG/.ProvisionActivity" --es room den --es hub_url "http://10.0.2.2:$PORT" --es tv_token standin-key >/dev/null
    sleep 3
    adb shell am start -W -n "$PKG/.HomeActivity" >/dev/null
    i=0; while [ "$i" -lt 20 ]; do
      [ "$(grep -c "ws open" "$log")" -gt "$before" ] && { sleep 4; return 0; }
      sleep 1; i=$((i + 1))
    done
    echo "      (the app did not reach the stand-in, try $try)" >>/out/checks.txt
  done
  return 1
}
# "A show": another app full screen in front. The TV image's Live Channels app; its Settings
# is a side panel with Home still showing behind it, which isn't another app in front.
show() { adb shell am start -n com.android.tv/.TvActivity >/dev/null; }
# Whether a window named NAME of type TYPE is on screen within 60 s (the listing kept in FILE),
# with a screenshot SHOT the moment it does.
seen_window() {   # seen_window NAME TYPE FILE SHOT
  i=0; while [ "$i" -lt 60 ]; do
    adb shell dumpsys window windows >"$3" 2>&1
    awk -v name="u0 $1}" -v type="ty=$2 " '/Window #/ { inside = index($0, name) > 0; typed = 0 }
      inside && index($0, type) { typed = 1 } inside && typed && /isOnScreen=true/ { found = 1 }
      END { exit !found }' "$3" && { sleep 1; shot "$4"; return 0; }
    sleep 1; i=$((i + 1))
  done; shot "$4"; return 1
}
# Whether a toast came up within 60 s, its window as the system logs it (it is up for a few
# seconds, between two looks; nothing else on the TV puts one up then), with a screenshot.
seen_toast() {   # seen_toast SHOT
  i=0; while [ "$i" -lt 60 ]; do
    adb logcat -d | grep -q "u0 Toast}" && { sleep 1; shot "$1"; adb logcat -d | grep -i "toast" >/out/toast-log.txt; return 0; }
    sleep 1; i=$((i + 1))
  done; shot "$1"; return 1
}

: >/out/checks.txt
adb wait-for-device
for i in $(seq 1 300); do [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 2; done
adb shell settings put system screen_off_timeout 1800000
adb shell svc power stayon true
key KEYCODE_WAKEUP
# adb drops the emulator for a moment just after boot on a busy runner: tried again
r=1; for try in 1 2 3 4 5; do
  adb wait-for-device; sleep 5
  adb install -r -g /out/tv.apk >/out/install.log 2>&1 && { r=0; break; }
done
check "the app installs" "$r"

# --- who: an app opened with nobody picked; the picker by D-pad; a kid's PIN by number keys
standin who
fresh
shot home-who
show
wait_for "Who's watching?" 20; check "who: an app with nobody picked goes Home and asks who's watching" $?
shot who
first="$(focused)"
key KEYCODE_DPAD_RIGHT
second="$(focused)"
key KEYCODE_DPAD_RIGHT
third="$(focused)"
echo "who: focus ${first} -> ${second} -> ${third}" >>/out/checks.txt
r=0; { [ -n "$first" ] && [ "$first" != "$second" ] && [ "$second" != "$third" ]; } || r=1
check "who: the D-pad moves the focus along the faces" "$r"
key KEYCODE_DPAD_LEFT KEYCODE_DPAD_CENTER
wait_for "Sam's PIN, or a grown-up's" 10; check "who: Sam asks for a PIN" $?
shot pin
key KEYCODE_4 KEYCODE_3 KEYCODE_2 KEYCODE_1
focus_on OK; check "who: after the number keys the focus is on OK" $?
key KEYCODE_DPAD_CENTER
sleep 2
heard() {   # heard LOG PYTHON-CONDITION-ON-m: whether the stand-in got such a kid_time message
  sed -n 's/^kid_time //p' "$1" | python3 -c 'import json, sys
sys.exit(0 if any(eval(sys.argv[1], {"m": m}) for m in map(json.loads, sys.stdin)) else 1)' "$2"
}
heard /out/standin-who.log 'm.get("op") == "viewer" and m.get("person") == "sam" and m.get("pin") == "4321"'; check "who: the remote's OK sends 4321, not 43211" $?

# --- warn: the heads-up over another app, and the toast without the overlay
standin warn
fresh
show
seen_window "$PKG" APPLICATION_OVERLAY /out/windows-warn.txt warn-chip; check "warn: the heads-up chip draws over the other app" $?
standin warn
OVERLAY=deny fresh
adb logcat -c
show
seen_toast warn-toast; check "warn: without the overlay a toast says it" $?

# --- up: the minutes run out mid-show
standin warn
fresh
show
start=$(date +%s)
wait_for "TV time is up for today, Robin" 420; check "up: time running out mid-show goes Home and says so" $?
took=$(( $(date +%s) - start ))
shot up
used=$(sed -n 's/^kid_time //p' /out/standin-warn.log | python3 -c 'import json, sys
print(sum(m.get("seconds", 0) for m in map(json.loads, sys.stdin) if m.get("op") == "used" and m.get("person") == "robin"))')
echo "up: 330 s left, Home after ${took} s, the TV reported ${used} s" >>/out/checks.txt
r=0; { [ "$used" -ge 325 ] && [ "$used" -le 335 ]; } || r=1
check "up: what the TV reported is the 5 1/2 minutes it had" "$r"

# --- wake: asleep, then awake, asks again
standin up
fresh
adb shell svc power stayon false
key KEYCODE_SLEEP
sleep 6
adb shell dumpsys power | grep -m1 -E "mWakefulness=" >>/out/checks.txt
key KEYCODE_WAKEUP
adb shell svc power stayon true
sleep 6
heard /out/standin-up.log 'm.get("op") == "ask"'; check "wake: waking the TV asks the server who's watching" $?
show
wait_for "Who's watching?" 20; check "wake: the picker is back" $?

# --- ar: the picker and the pad in Arabic
standin who ar
fresh
show
wait_for "من يشاهد؟" 20; check "ar: the picker in Arabic" $?
shot who-ar
robin="$(where -p "Robin · " | cut -d' ' -f1)"; sam="$(where -p "Sam · " | cut -d' ' -f1)"
ui >/out/ui-who-ar.xml
# the remote's left is the next face in Arabic: Sam
key KEYCODE_DPAD_LEFT KEYCODE_DPAD_CENTER
sleep 2
shot pin-ar
ui >/out/ui-pin-ar.xml
one="$(where 1 | cut -d' ' -f1)"; three="$(where 3 | cut -d' ' -f1)"
r=0; { [ -n "$robin" ] && [ -n "$sam" ] && [ "$robin" -gt "$sam" ]; } || r=1
check "ar: the faces run from the right (Robin first)" "$r"
echo "ar: Robin at x=${robin:-?}, Sam at x=${sam:-?}, pad 1 at x=${one:-?}, 3 at x=${three:-?}" >>/out/checks.txt
r=0; { [ -n "$one" ] && [ -n "$three" ] && [ "$one" -lt "$three" ]; } || r=1
check "ar: the PIN pad still reads 1 2 3 from the left" "$r"

kill "$SPID" 2>/dev/null
exit "$fails"
