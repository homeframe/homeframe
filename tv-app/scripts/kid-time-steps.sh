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
settings() { adb shell am start -a android.settings.SETTINGS >/dev/null; }
# Whether a window named NAME of type TYPE shows within 15 s (the listing kept in FILE).
seen_window() {   # seen_window NAME TYPE FILE
  i=0; while [ "$i" -lt 15 ]; do
    adb shell dumpsys window windows >"$3" 2>&1
    grep -A3 "u0 $1}" "$3" | grep -q "ty=$2 " && return 0; sleep 1; i=$((i + 1))
  done; return 1
}

: >/out/checks.txt
adb wait-for-device
for i in $(seq 1 300); do [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 2; done
adb shell settings put system screen_off_timeout 1800000
adb shell svc power stayon true
key KEYCODE_WAKEUP
adb install -r -g /out/tv.apk >/out/install.log 2>&1
check "the app installs" $?

# --- who: an app opened with nobody picked; the picker by D-pad; a kid's PIN by number keys
standin who
fresh
shot home-who
settings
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
grep -q '"op": "viewer", "person": "sam", "pin": "4321"' /out/standin-who.log; check "who: the remote's OK sends 4321, not 43211" $?

# --- warn: the heads-up over another app, and the toast without the overlay
standin warn
fresh
settings
seen_window "$PKG" APPLICATION_OVERLAY /out/windows-warn.txt; check "warn: the heads-up chip draws over Settings" $?
shot warn-chip
standin warn
OVERLAY=deny fresh
settings
seen_window Toast TOAST /out/windows-toast.txt; check "warn: without the overlay a toast says it" $?
shot warn-toast

# --- up: the minutes run out mid-show
standin warn
fresh
settings
start=$(date +%s)
wait_for "TV time is up for today, Robin" 400; check "up: time running out mid-show goes Home and says so" $?
took=$(( $(date +%s) - start ))
shot up
used=$(sed -n 's/^kid_time //p' /out/standin-warn.log | python3 -c 'import json, sys
print(sum(m.get("seconds", 0) for m in map(json.loads, sys.stdin) if m.get("op") == "used" and m.get("person") == "robin"))')
echo "up: 300 s left, Home after ${took} s, the TV reported ${used} s" >>/out/checks.txt
r=0; { [ "$used" -ge 295 ] && [ "$used" -le 305 ]; } || r=1
check "up: what the TV reported is the five minutes it had" "$r"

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
grep -q '"op": "ask"' /out/standin-up.log; check "wake: waking the TV asks the server who's watching" $?
settings
wait_for "Who's watching?" 20; check "wake: the picker is back" $?

# --- ar: the picker and the pad in Arabic
standin who ar
fresh
settings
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
