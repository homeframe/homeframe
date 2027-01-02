#!/usr/bin/env bash
# The steps of scripts/tv-kid-time-emulator.sh (#364), which starts what they need: run from
# there. Each check is one line of $OUT/checks.txt, "ok" or "FAIL".
# shellcheck disable=SC2319  # `[ ... ]; check "words" $?` hands over the condition's own status
set -u          # (no pipefail: `dumpsys | grep -m1` ends its writer early, which is no failure)
PKG=app.homeframe.tv
SHOW=app.homeframe.standin
STOCK=com.google.android.tvlauncher
CHECKS="$OUT/checks.txt"
fails=0

# --- the two machines ---------------------------------------------------------------------
a() { docker exec -i -e ANDROID_SERIAL=emulator-5554 "$EMU" adb shell "$@" </dev/null; }
adbx() { docker exec -i -e ANDROID_SERIAL=emulator-5554 "$EMU" adb "$@" </dev/null; }
house() { house_ "$@" | { [ "$1" = give ] && cat >/dev/null || cat; }; }
house_() { docker exec -i "$DEMO" python3 - "$@" <"$ROOT/tv-app/scripts/kid-time-house.py"; }
outage() { docker exec "$DEMO" curl -s -X POST "http://127.0.0.1:8125/server/$1" >/dev/null; }

check() {   # check NAME STATUS [SHOT]: a failure keeps a screenshot
  if [ "$2" = 0 ]; then echo "ok    $1" >>"$CHECKS"; else
    echo "FAIL  $1" >>"$CHECKS"; fails=$((fails + 1)); shot "fail-$fails"; echo "      $(front) | $(words | tr '\n' '|' | cut -c1-300)" >>"$CHECKS"
  fi
}
note() { echo "      $*" >>"$CHECKS"; }

# --- what the TV shows, plays and has in front --------------------------------------------
# (a dump that fails, on a screen that never sits still, must not read as the one before it)
ui() { a 'for i in 1 2 3 4 5 6; do rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml >/dev/null 2>&1; [ -s /sdcard/ui.xml ] && break; sleep 1; done; cat /sdcard/ui.xml 2>/dev/null'; }
words() { ui | grep -oE 'text="[^"]+"' | sed 's/^text="//; s/"$//; s/&apos;/'"'"'/g; s/&#39;/'"'"'/g'; }
has() { words | grep -F -q -- "$1"; }
wait_for() { local end=$((SECONDS + ${2:-20})); while :; do has "$1" && return 0; [ "$SECONDS" -lt "$end" ] || return 1; sleep 0.5; done; }
front() { a dumpsys activity activities | grep -m1 -oE 'topResumedActivity=.*' | grep -oE 'u0 [^ ]+' | cut -c4-; }
home_in_front() { front | grep -q "$PKG/.HomeActivity"; }
wait_home() { local i=0; while [ "$i" -lt "${1:-15}" ]; do home_in_front && return 0; sleep 1; i=$((i + 1)); done; return 1; }
# Players with sound going now: Android's own list, by app.
uid_of() { a cmd package list packages -U "$1" | tr -d '\r' | sed -n "s/^package:$1 uid://p"; }
loud() { a dumpsys audio | grep -E "AudioPlaybackConfiguration.*u/pid:$(uid_of "$1")/.*state:started" | grep -v SONIFICATION; }
quiet() { local i=0; while [ "$i" -lt "${2:-8}" ]; do [ -z "$(loud "$1")" ] && return 0; sleep 1; i=$((i + 1)); done; return 1; }
shot() { adbx exec-out screencap -p >"$OUT/$1.png"; }
key() { local k; for k in "$@"; do a input keyevent "$k"; sleep 0.5; done; }
BOUNDS='s/.*bounds="\[\([0-9]*\),\([0-9]*\)\]\[\([0-9]*\),\([0-9]*\)\]".*/\1 \2 \3 \4/p'
# Whether the focused button holds TEXT (Compose's button carries none itself: by its place).
focus_on() {
  local x xy box; x="$(ui | sed "s/&apos;/'/g" | tr '>' '\n')"
  xy="$(grep -F "text=\"$1" <<<"$x" | head -n 1 | sed -n "$BOUNDS" | awk '{ print int(($1 + $3) / 2), int(($2 + $4) / 2) }')"
  box="$(grep 'focused="true"' <<<"$x" | tail -n 1 | sed -n "$BOUNDS")"
  [ -n "$xy" ] && [ -n "$box" ] && echo "$xy $box" | awk '{ exit !($1 >= $3 && $1 <= $5 && $2 >= $4 && $2 <= $6) }'
}
go_to() { local i; for i in $(seq 1 "${3:-10}"); do focus_on "$1" && return 0; key "$2"; done; focus_on "$1"; }
x_of() { ui | tr '>' '\n' | grep -F "text=\"$1" | head -n 1 | sed -n "$BOUNDS" | awk '{ print int(($1 + $3) / 2) }'; }

# --- the house and the TV set up ----------------------------------------------------------
provision() {   # the app with nothing kept, paired with the demo server
  a pm clear "$PKG" >/dev/null
  a appops set "$PKG" GET_USAGE_STATS allow
  a appops set "$PKG" SYSTEM_ALERT_WINDOW allow
  a pm grant "$PKG" android.permission.POST_NOTIFICATIONS
  a cmd notification allow_listener "$PKG/$PKG.MediaWatch"
  # the home app as Homeframe's own setup makes it one where the TV's launcher won't give way
  a cmd package set-home-activity "$PKG/.HomeActivity" >/dev/null
  a pm disable-user --user 0 "$STOCK" >/dev/null
  a am start -W -n "$PKG/.ProvisionActivity" --es room living_room --es hub_url http://10.0.2.2:8520 --es tv_token "$(house token)" >/dev/null
  sleep 2; key HOME; online
}
online() { local i; for i in $(seq 1 30); do house state 2>/dev/null | grep -q '"home_visible"' && return 0; sleep 2; done; return 1; }
restart_app() { a am kill "$PKG"; a am force-stop "$PKG"; a am start -W -a android.intent.action.MAIN -c android.intent.category.HOME >/dev/null; sleep 8; }
WHO_BODY="Pick your face"
# Who's watching, picked on the TV as a person does: the chip's screen, a face, a PIN if asked.
picker() {
  local _
  for _ in 1 2 3; do
    # (a screen still up with a reason that has passed closes itself first: opened again)
    a am start -W -a android.intent.action.MAIN -c android.intent.category.HOME -n "$PKG/.HomeActivity" --es screen kid_time >/dev/null
    sleep 1; has "Switch who" && go_to "Switch who" DPAD_DOWN 4 && key DPAD_CENTER
    wait_for "$WHO_BODY" 6 && break
  done
  sleep 1
}
pick() {   # pick NAME [PIN]
  picker
  go_to "$1" DPAD_RIGHT 8 || go_to "$1" DPAD_LEFT 8 || go_to "$1" DPAD_DOWN 3 || { note "no $1 on the picker"; return 1; }
  key DPAD_CENTER
  if [ -n "${2:-}" ]; then sleep 1.5; for d in $(grep -o . <<<"$2"); do key "KEYCODE_$d"; done; key DPAD_CENTER; fi
  sleep 3
}
sleep_wake() { a svc power stayon false; key SLEEP; sleep "${1:-5}"; key WAKEUP; a svc power stayon true; sleep 5; }
show() { a am start -n "$SHOW/.Show" --es mode "${1:-polite}" >/dev/null; }
stop_show() { a am force-stop "$SHOW"; }
used() { house used "$1"; }

: >"$CHECKS"
for i in $(seq 1 200); do [ "$(a getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 2; done
a settings put system screen_off_timeout 1800000; a svc power stayon true; key WAKEUP
for p in "$PKG" "$SHOW"; do adbx uninstall "$p" >/dev/null 2>&1; done          # (another build's debug key)
for i in 1 2 3; do adbx install -r -g /out/tv.apk >"$OUT/install.log" 2>&1 && break; sleep 5; done
check "the app installs" $?
adbx install -r -g /out/show.apk >>"$OUT/install.log" 2>&1; check "the stand-in installs" $?
house setup >/dev/null 2>&1 || true        # (a second run finds the family there)
house family 0
provision; check "the TV is on the demo server" $?

# --- who: the picker and the PIN pad ------------------------------------------------------
step_who() {
  house give robin 60; house give sky 45
  provision; sleep_wake          # (waking asks again, whoever the run before this one left watching)
  show; wait_for "Who's watching?" 20; check "who: an app opened with nobody picked: who's watching" $?
  sleep 2; shot who; stop_show
  local seen=""
  for _ in 1 2 3 4; do seen="$seen$(ui | tr '>' '\n' | grep 'focused="true"' | tail -n 1 | sed -n "$BOUNDS")\n"; key DPAD_RIGHT; done
  [ "$(printf "%b" "$seen" | sort -u | wc -l)" = 4 ]; check "who: each press of Right is the next face" $?
  key BACK; pick Sky
  has "Sky's PIN, or a grown-up's"; check "pin: Sky asks for a PIN" $?
  focus_on 1; check "pin: the pad opens on 1" $?
  key DPAD_RIGHT DPAD_DOWN; focus_on 5; check "pin: Right and Down reach 5" $?
  key DPAD_DOWN DPAD_DOWN DPAD_RIGHT; focus_on OK; check "pin: and OK" $?
  key DPAD_LEFT DPAD_LEFT; focus_on Delete; check "pin: and Delete" $?
  key KEYCODE_9 KEYCODE_9 KEYCODE_9 KEYCODE_9; shot pin; key DPAD_CENTER
  wait_for "That PIN isn't right" 8; check "pin: a wrong one is refused, in words" $?
  key KEYCODE_4 KEYCODE_3 KEYCODE_2 KEYCODE_1; focus_on OK; check "pin: after the number keys, OK is next" $?
  key DPAD_CENTER; sleep 3; has "Sky ·"; check "pin: 4321 and OK: Sky is watching" $?
  pick Grown-up; has "A grown-up's PIN"; check "pin: the grown-up's is asked for" $?
  key DPAD_CENTER DPAD_RIGHT DPAD_CENTER DPAD_RIGHT DPAD_CENTER DPAD_DOWN DPAD_LEFT DPAD_LEFT DPAD_CENTER      # 1 2 3 4
  key DPAD_DOWN DPAD_DOWN DPAD_RIGHT DPAD_RIGHT DPAD_CENTER; sleep 4                                            # OK
  has "Grown-up watching"; check "pin: the grown-up's, with the arrows alone" $?
  # a big family: the grown-up's button is still there to press
  house family 8; key HOME; sleep 4; picker; wait_for "Cousin 4" 15; check "who: a family of eight is all there" $?; shot family
  go_to Grown-up DPAD_RIGHT 8 || go_to Grown-up DPAD_DOWN 3 || go_to Grown-up DPAD_RIGHT 8; check "who: eight kids: the arrows still reach Grown-up" $?
  house family 0; key BACK
}

# --- ways: every way into an app ----------------------------------------------------------
# After a way in: home in front with the WORDS, no sound; and with Back and Home pressed as a
# kid would, neither the show nor its sound is there.
locked() {   # locked NAME WORDS
  local r=1; wait_home 15 && wait_for "$2" 15 && r=0; check "$1: the screen that says why" "$r"
  quiet "$SHOW"; check "$1: and no sound" $?
  key BACK BACK BACK; r=0; shown && r=1; key HOME BACK; shown && r=1; sleep 2; shown && r=1; quiet "$SHOW" 1 || r=1
  check "$1: Back and Home don't get past it" "$r"
}
shown() { front | grep -qE "$SHOW|LiveTvActivity"; }
way() {
  case "$1" in
    tile) key HOME; sleep 2; go_to "A show" DPAD_DOWN 5 || go_to "A show" DPAD_LEFT 6 || note "no tile for the show"; key DPAD_CENTER ;;
    button) show ;;
    launcher) a pm enable "$STOCK" >/dev/null; sleep 2; a am start -n "$STOCK/.MainActivity" >/dev/null; sleep 3; show ;;
    link) a am start -a android.intent.action.VIEW -n "$SHOW/.Show" -d https://example.com/show >/dev/null ;;
    recents) a cmd activity task-from-recents >/dev/null 2>&1; bring_back ;;
    notification) notification ;;
  esac
}
# The show's own task brought back, as choosing it in Recents does (the emulator's remote
# image has no Recents screen to choose it in).
bring_back() {
  local id; id="$(a dumpsys activity recents | grep -oE "#[0-9]+ .*$SHOW" | head -n 1 | grep -oE '[0-9]+' | head -n 1)"
  a am start --activity-reorder-to-front -n "$SHOW/.Show" >/dev/null; note "recents: task ${id:-?} brought back"
}
# A notification's own tap: posted by the show, opened through the PendingIntent it carries.
notification() { a am start -n "$SHOW/.Show" --ez notify true >/dev/null; sleep 2; a am start -n "$SHOW/.Tap" >/dev/null; }

step_notice() {
  house apps robin; house give robin 0; sleep 2; pick Robin; stop_show; key HOME; sleep 1
  way notification; locked "time up, by notification" "TV time is up for today, Robin"
}
step_ways() {
  local w
  house config "{\"favorites\": [{\"package\": \"$SHOW\", \"icon\": \"glyph\"}], \"live_tv\": true}"
  house apps robin; house give robin 0; sleep 2; pick Robin
  for w in tile button launcher link recents; do
    stop_show; key HOME; sleep 1; way "$w"; locked "time up, by $w" "TV time is up for today, Robin"
    [ "$w" != launcher ] || a pm disable-user --user 0 "$STOCK" >/dev/null
  done
  house give robin 60 chores; sleep 2
  for w in tile button; do stop_show; way "$w"; locked "chores first, by $w" "Chores first, Robin"; done
  house give robin 60; house apps robin blocked "$SHOW" homeframe.live_tv; sleep 2
  for w in tile button; do stop_show; way "$w"; locked "blocked, by $w" "That app isn't for Robin"; done
  shot blocked
  house apps robin; house give robin 0; sleep 2; stop_show; key HOME; sleep 1
  live_tile; locked "time up, by Live TV's row" "TV time is up for today, Robin"
  house live >/dev/null; locked "time up, Live TV from a wall" "TV time is up for today, Robin"
  # again and again, as fast as a kid can press it: how much of the show gets through
  a logcat -c; for _ in 1 2 3 4 5 6; do show; sleep 2; done; sleep 4
  note "six tries in a row: $(a logcat -d -s StandinShow | grep -c 'sound on') with sound, $(home_in_front && echo 'home after')"
  quiet "$SHOW"; check "six tries in a row end at home, quiet" $?
}
live_tile() {   # the Live TV row's first channel, from Home
  key HOME; sleep 2; go_to Guide DPAD_UP 4 || go_to Guide DPAD_LEFT 4; key DPAD_RIGHT
  focus_on "Harbor Lights" || note "not on the channel"; key DPAD_CENTER
}

# --- settings: the TV's Settings and clock ------------------------------------------------
step_settings() {
  house give robin 30; sleep 1; pick Robin; stop_show
  a am start -a android.settings.SETTINGS >/dev/null; locked "Settings, by a kid" "That app isn't for Robin"
  local before after now; show; sleep 20
  now="$(date +%s)"; before="$(used robin)"
  a cmd alarm set-time $(((now - 86400) * 1000)); note "the TV says $(a date) now"
  stop_show; key HOME; sleep 3; show
  sleep 75; after="$(used robin)"; note "the server counted $((after - before)) s in about 80 s with the clock a day back"
  [ $((after - before)) -ge 55 ]; check "clock a day back: the show is still seen and counted, today" $?
  house give robin 1; wait_for "TV time is up for today, Robin" 150; check "clock a day back: time still runs out" $?
  a cmd alarm set-time $(($(date +%s) * 1000)); stop_show
}

# --- sound: a show that plays on ----------------------------------------------------------
step_sound() {
  local mode
  for mode in session rude; do
    stop_show; house give robin 2; sleep 1; pick Robin; show "$mode"; sleep 6
    [ -n "$(loud "$SHOW")" ]; check "sound, $mode: it is heard while there is time" $?
    wait_for "TV time is up for today, Robin" 200; check "sound, $mode: time runs out: home" $?
    quiet "$SHOW" 10; check "sound, $mode: and it stops playing behind Home" $?
    sleep 8; quiet "$SHOW" 1; check "sound, $mode: and stays stopped" $?
  done
  stop_show; house give robin 60; house apps robin free "$SHOW"; sleep 2; show session; sleep 4; key HOME; sleep 6
  [ -n "$(loud "$SHOW")" ]; check "sound: a free app's music behind Home is left alone" $?
  house apps robin; stop_show
}

# --- live: time up in the middle of a channel ---------------------------------------------
step_live() {
  docker exec "$DEMO" sh -c 'curl -s -o /dev/null http://127.0.0.1:8038/' || {
    docker exec -i "$DEMO" sh -c 'cat >/tmp/house.py' <"$ROOT/tv-app/scripts/kid-time-house.py"
    docker exec -d "$DEMO" python3 /tmp/house.py streams; sleep 15; }
  adbx reverse tcp:8038 tcp:8038 >/dev/null; house tunarr 8038; sleep 20; key HOME
  house give robin 2; sleep 1; pick Robin; live_tile; sleep 15; shot live
  front | grep -q LiveTvActivity; check "live: a channel is on" $?
  [ -n "$(loud "$PKG")" ]; check "live: and heard" $?
  wait_for "TV time is up for today, Robin" 200; check "live: time runs out mid-channel: home" $?
  quiet "$PKG" 5; check "live: its player is gone, sound and all" $?
  ! a dumpsys activity activities | grep -q "LiveTvActivity"; check "live: and its screen with it" $?
  ! a dumpsys media.resource_manager | grep -A3 "Pid: $(a pidof "$PKG" | tr -d '\r')" | grep -qi codec; check "live: and its decoders" $?
  a dumpsys audio | sed -n '/Audio Focus stack/,/^$/p' | head -n 6 >"$OUT/live-focus.txt"
  ! grep -q "pack: $PKG" "$OUT/live-focus.txt"; check "live: and lets go of the audio focus" $?
  key BACK; sleep 2; home_in_front; check "live: Back doesn't bring it back" $?
}

# --- warn: the heads-up -------------------------------------------------------------------
overlay_up() { a dumpsys window windows | awk -v n="u0 $PKG}" '/Window #/ { i = index($0, n) > 0; t = 0 } i && /ty=APPLICATION_OVERLAY/ { t = 1 } i && t && /isOnScreen=true/ { f = 1 } END { exit !f }'; }
toast_up() { a dumpsys window windows | grep -q "ty=TOAST"; }
step_warn() {   # (7 minutes: the heads-up is at 5, and comes again only after a minute more than that)
  local i r
  stop_show; house give robin 7; sleep 1; pick Robin; show
  i=$((SECONDS + 200)); r=1; while [ "$SECONDS" -lt "$i" ]; do overlay_up && { r=0; break; }; sleep 1; done; sleep 1; shot warn-card
  check "warn: the card over another app" "$r"
  front | grep -q "$SHOW"; check "warn: and the show goes on under it" $?
  stop_show; house give robin 7; a appops set "$PKG" SYSTEM_ALERT_WINDOW deny; sleep 1; pick Robin; a logcat -c; show
  i=$((SECONDS + 200)); r=1; while [ "$SECONDS" -lt "$i" ]; do toast_up && { r=0; break; }; sleep 0.5; done; shot warn-toast
  check "warn: without the permission, a short message" "$r"
  house state | grep -q '"overlay": false'; check "warn: and the server knows (the admin says so)" $?
  house give robin 1; sleep 2; wait_for "TV time is up for today, Robin" 150; check "warn: without the permission, the end still goes home" $?
  a pm revoke "$PKG" android.permission.POST_NOTIFICATIONS; a appops set "$PKG" POST_NOTIFICATION ignore; sleep 2; restart_app; sleep 5
  house state | grep -q '"notifications": false'; check "warn: no notifications either: the server knows that too" $?
  provision; stop_show
}
step_blind() {
  a appops set "$PKG" GET_USAGE_STATS ignore; sleep 1; restart_app; sleep 5
  house state | grep -q '"usage_access": false'; check "warn: no usage access: the server knows" $?
  house give robin 1; sleep 1; pick Robin; stop_show; show
  wait_for "TV time is up for today, Robin" 160; check "warn: no usage access: time still counts and ends" $?
  note "$(house state | grep -oE '"(home_visible|foreground)": [^,]*' | tr '\n' ' ') used $(used robin)"
  provision; stop_show
}

# --- wake ---------------------------------------------------------------------------------
step_wake() {
  house give robin 60; sleep 1; pick Grown-up 1234; stop_show; show; sleep 5
  front | grep -q "$SHOW"; check "wake: a grown-up's show is on" $?
  sleep_wake; wait_for "Who's watching?" 12; check "wake: asleep and awake: who's watching, and the show is gone" $?
  key HOME; pick Grown-up 1234; outage stop; sleep 4
  sleep_wake; show; wait_for "Who's watching?" 12; check "wake: with the server away too" $?
  stop_show; pick Sky; has "Sky's PIN"; check "wake: no server: a kid with a PIN is still asked for it" $?
  key BACK; pick Robin; sleep 1; has "Robin ·"; check "wake: no server: a kid without one can watch, on this TV's count" $?
  outage start; sleep 30; show; sleep 6; front | grep -q "$SHOW"; check "wake: the server back: Robin still, not the grown-up" $?
  stop_show; pick Grown-up 1234; key HOME
  adbx reboot; sleep 30; for i in $(seq 1 100); do [ "$(a getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 2; done; sleep 25
  a svc power stayon true; key WAKEUP; show; wait_for "Who's watching?" 25; check "wake: the TV restarted: who's watching, not yesterday's grown-up" $?
  stop_show
}

# --- ar -----------------------------------------------------------------------------------
step_ar() {
  house give robin 60; house give sky 45; house config '{"locale": {"language": "ar"}}'; provision; sleep 4
  show; wait_for "من يشاهد؟" 20; check "ar: the picker in Arabic" $?
  sleep 2; shot ar-who
  [ "$(x_of "Jamie")" -gt "$(x_of "Sky")" ]; check "ar: the faces run from the right" $?
  local i; for i in 1 2 3 4; do focus_on Sky && break; key DPAD_LEFT; done; focus_on Sky; check "ar: Left is the next face" $?
  key DPAD_CENTER; sleep 2; shot ar-pin
  [ "$(x_of "1\"")" -lt "$(x_of "3\"")" ]; check "ar: the pad still reads 1 2 3" $?
  key DPAD_RIGHT; focus_on 2; check "ar: and Right goes from 1 to 2" $?
  key BACK BACK; stop_show; house give robin 0; sleep 1
  a am start -W -a android.intent.action.MAIN -c android.intent.category.HOME -n "$PKG/.HomeActivity" --es screen kid_time >/dev/null; sleep 2
  for i in 1 2 3 4; do focus_on Robin && break; key DPAD_LEFT; done; key DPAD_CENTER; sleep 3; show; sleep 7; shot ar-up
  home_in_front; check "ar: time up" $?
  house config '{"locale": null}'; stop_show; provision
}

# --- away: the server gone, the app killed ------------------------------------------------
within() { [ "$1" -ge $(($2 - $3)) ] && [ "$1" -le $(($2 + $3)) ]; }
step_away() {
  local t0 t1 before after
  stop_show; house give robin 30; sleep 1; pick Robin; before="$(used robin)"; show; t0=$(date +%s)
  sleep 40; outage stop; note "the server stopped"; sleep 80; outage start; note "and started"; sleep 75
  key HOME; t1=$(date +%s); stop_show; sleep 65; after="$(used robin)"
  note "stopped: $((t1 - t0)) s of the show, the server counted $((after - before)) s"
  within $((after - before)) $((t1 - t0)) 4; check "away: a server stopped mid-show misses nothing" $?
  before="$after"; show; t0=$(date +%s)
  sleep 50; docker pause "$DEMO" >/dev/null; sleep 90; docker unpause "$DEMO" >/dev/null; sleep 70
  key HOME; t1=$(date +%s); stop_show; sleep 65; after="$(used robin)"
  note "frozen: $((t1 - t0)) s of the show, the server counted $((after - before)) s"
  within $((after - before)) $((t1 - t0)) 4; check "away: a server that stops answering counts each minute once" $?
  before="$after"; show; t0=$(date +%s); sleep 30
  a run-as "$PKG" kill -9 "$(a pidof "$PKG" | tr -d '\r')"; note "the app killed"; sleep 50
  key HOME; t1=$(date +%s); stop_show; sleep 65; after="$(used robin)"
  note "killed: $((t1 - t0)) s of the show, the server counted $((after - before)) s"
  within $((after - before)) $((t1 - t0)) 8; check "away: the app killed mid-show misses nothing" $?
  outage stop; sleep 3; house_gone_up
}
# Time running out with the server away.
house_gone_up() {
  outage start; sleep 25; house give robin 2; sleep 2; pick Robin; show; sleep 5; outage stop
  wait_for "TV time is up for today, Robin" 200; check "away: time runs out with no server there" $?
  quiet "$SHOW"; check "away: and it is quiet" $?
  outage start; sleep 30; stop_show
}

# --- long ---------------------------------------------------------------------------------
step_long() {
  local min="${COUNT_MIN:-10}" t0 before after took given
  stop_show; given="$(house_ give robin "$min")"; sleep 1; pick Robin; before="$(used robin)"; show; t0=$(date +%s)
  while ! home_in_front && [ $(($(date +%s) - t0)) -lt $((given + 60)) ]; do sleep 1; done
  took=$(($(date +%s) - t0)); sleep 4; after="$(used robin)"
  note "$given s given: home after $took s, the server counted $((after - before)) s"
  within "$took" "$given" 6; check "long: the show ends when its minutes do" $?
  within $((after - before)) "$given" 1; check "long: and the server has every second" $?
  stop_show
}

for s in "$@"; do echo "--- $s" >>"$CHECKS"; "step_$s"; done
echo "$fails failed" >>"$CHECKS"
[ "$fails" = 0 ]
