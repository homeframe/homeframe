#!/usr/bin/env bash
# TV time for kids on an Android TV emulator (#364), against a whole made-up house: this
# tree's demo server (deploy/Dockerfile, target demo), with a family of its own (Robin; Sky,
# PIN 4321; Kai, no limit; the grown-up's PIN is 1234; tv-app/scripts/kid-time-house.py).
# What is real: the TV app (a debug build), the server and its count, Android 14 TV. What
# stands in: "A show" (tv-app/scripts/standin-app), an app that plays a tone and behaves as
# well or badly as it is told, for the streaming apps an emulator hasn't got; and a test
# picture for Live TV. Each step is checked from the screen's words, the players Android has
# running (`dumpsys audio`: sound, not just the picture), and the server's own count.
#
#   who      the picker and the PIN pad by D-pad and number keys; a family of eight
#   ways     every way into an app, for each reason: tile, app button, system launcher,
#            recents, a link, Live TV's row, a wall; then Back and Home
#   notice   the same by an app's notification
#   settings the TV's Settings, and its clock set back a day, by a kid
#   sound    a show that plays on behind Home, with and without a media session
#   live     Live TV: time runs out mid-channel; the player goes, not only the picture
#   warn     the heads-up over another app; without "Display over other apps"; without
#            notifications either; what the server is told
#   blind    without "Usage access": time still counts and ends
#   wake     asleep and awake; the same with the server away; the TV restarted
#   ar       the picker and the PIN pad in Arabic
#   away     the server stopped, then frozen, mid-show; the app killed; what it counted
#   long     ten minutes of a show against the server's count (COUNT_MIN=n: n minutes)
#
#   scripts/tv-kid-time-emulator.sh [OUT]                 all of them, about 45 minutes
#   STEPS="live away" scripts/tv-kid-time-emulator.sh     some
#   APK=app-direct-debug.apk DEMO_IMAGE=name KEEP=1 ...   a build and a demo image you already
#            have; the emulator left running for the next time (KEEP=1), to be removed by hand
#
# By hand, on the CI runner (it needs /dev/kvm; CI has no emulator lane), never on a house
# server. Two containers with no network but each other's loopback. OUT: checks.txt,
# screenshots, both logs. Exit status: nonzero on any failed check.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
OUT="${1:-$ROOT/.tv-kid-time}"
[ -e /dev/kvm ] || { echo "tv-kid-time: no /dev/kvm here (run it on the CI runner)" >&2; exit 2; }
mkdir -p "$OUT"
DEMO="${DEMO_NAME:-hf-tv-kid-time-demo}"
EMU="${EMU_NAME:-hf-tv-kid-time-emu}"

docker image inspect homeframe-android >/dev/null 2>&1 \
  || docker build -q -t homeframe-android -f tv-app/build-env/Dockerfile.android tv-app/build-env >/dev/null
docker image inspect homeframe-emulator-tv >/dev/null 2>&1 \
  || docker build -q -t homeframe-emulator-tv -f tv-app/build-env/Dockerfile.emulator-tv tv-app/build-env >/dev/null
if [ -z "${DEMO_IMAGE:-}" ]; then
  DEMO_IMAGE=homeframe-demo:tv-kid-time
  nice -n 10 docker build -q --target demo -f deploy/Dockerfile -t "$DEMO_IMAGE" . >/dev/null
fi
if [ -z "${APK:-}" ]; then
  APK="tv-app/app/build/outputs/apk/direct/debug/app-direct-debug.apk"
  docker run --rm --cpus="${CI_CPUS:-3}" -v "$ROOT/tv-app:/src" -v homeframe-tv-kid-time-gradle:/home/gradle/.gradle \
    -e GRADLE_USER_HOME=/home/gradle/.gradle -w /src homeframe-android \
    gradle --no-daemon -q --max-workers=2 :app:assembleDirectDebug
fi
[ -f "$APK" ] || { echo "tv-kid-time: no APK at $APK" >&2; exit 2; }
[ "$APK" -ef "$OUT/tv.apk" ] || cp "$APK" "$OUT/tv.apk"
docker run --rm -v "$ROOT/tv-app/scripts/standin-app:/app:ro" -v "$OUT:/out" homeframe-android sh /app/build.sh /app /out/show.apk

cleanup() { [ -n "${KEEP:-}" ] || docker rm -f "$EMU" "$DEMO" >/dev/null 2>&1 || true; }
trap cleanup EXIT
if [ "$(docker inspect -f '{{.State.Running}}' "$EMU" 2>/dev/null)" != true ]; then
  docker rm -f "$EMU" "$DEMO" >/dev/null 2>&1 || true
  # (no watchdog: a busy runner, or the step that freezes the server, must not restart it)
  docker run -d --name "$DEMO" --label homelab.ephemeral=true --network none --cpus=1.5 \
    -e HOMEFRAME_LOOP_WATCHDOG=0 -e HOMEFRAME_DEMO_CONTROL_PORT=8125 -e TZ=America/Chicago "$DEMO_IMAGE" >/dev/null
  docker run -d --name "$EMU" --label homelab.ephemeral=true --device /dev/kvm --network "container:$DEMO" \
    --cpus="${CI_CPUS:-3}" -e ANDROID_SERIAL=emulator-5554 -v "$OUT:/out" homeframe-emulator-tv sh -c '
      adb start-server >/dev/null 2>&1
      /opt/android-sdk/emulator/emulator -avd tv -no-window -no-audio -no-boot-anim -no-snapshot \
        -gpu swiftshader_indirect -memory 3072 -cores 2 -accel on >/out/emulator.log 2>&1 &
      sleep infinity' >/dev/null
fi

for _ in $(seq 1 90); do [ "$(docker inspect -f '{{.State.Health.Status}}' "$DEMO")" = healthy ] && break; sleep 2; done
export DEMO EMU OUT ROOT
rc=0
bash tv-app/scripts/kid-time-steps.sh ${STEPS:-who ways notice settings sound live warn blind wake ar away long} || rc=$?
docker exec -e ANDROID_SERIAL=emulator-5554 "$EMU" sh -c 'adb logcat -d >/out/logcat.txt 2>/dev/null' || true
docker logs "$DEMO" >"$OUT/server.log" 2>&1 || true
docker exec "$EMU" chown -R "$(id -u):$(id -g)" /out || true
cat "$OUT/checks.txt"
exit $rc
