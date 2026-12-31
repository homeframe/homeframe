#!/usr/bin/env bash
# TV time for kids on an Android TV emulator (#364): what the leftovers' "on a real TV"
# checks can see without one. The TV app (a debug build) talks to the stand-in server
# (ios-app/tools/tv-standin.py: Robin, Sam with PIN 4321, Kai with no limit; grown-up
# PIN 1234), set up over ADB as a house's server would, and each step is checked from
# the screen's own words (uiautomator), what the stand-in heard, and a screenshot:
#
#   who      an app opened with nobody picked: Home, "Who's watching?"; the D-pad's
#            focus on the picker; Sam's PIN typed on the remote's number keys, then OK
#   warn     Robin with 5 1/2 minutes left, another app in front: the heads-up chip over it;
#            again without "Display over other apps": the toast instead
#   up       the minutes run out mid-show: Home, "TV time is up"; what the TV reported
#            adds up to the time it was in front
#   wake     the TV put to sleep and woken: "Who's watching?" again
#   ar       the picker and the PIN pad in Arabic: the layout mirrored, the pad not
#
#   scripts/tv-kid-time-emulator.sh [OUT]
#   APK=path/to/app-direct-debug.apk scripts/tv-kid-time-emulator.sh   a build you already have
#
# By hand, on the CI runner (it needs /dev/kvm; CI has no emulator lane), never on a
# house server. Needs Docker. Builds, when missing: the TV app's debug APK (Gradle in
# homeframe-android) and the emulator image (tv-app/build-env/Dockerfile.emulator-tv:
# Android 14 TV, 1080p). One container with no network: the emulator, its adb, and the
# stand-in on its loopback, which the emulator reaches at 10.0.2.2. About fifteen
# minutes. Exit status: nonzero on any failed check. OUT: screenshots, the stand-in's
# logs, logcat, and checks.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
OUT="${1:-$ROOT/.tv-kid-time}"
[ -e /dev/kvm ] || { echo "tv-kid-time: no /dev/kvm here (run it on the CI runner)" >&2; exit 2; }
mkdir -p "$OUT"

docker image inspect homeframe-android >/dev/null 2>&1 \
  || docker build -q -t homeframe-android -f tv-app/build-env/Dockerfile.android tv-app/build-env >/dev/null
docker image inspect homeframe-emulator-tv >/dev/null 2>&1 \
  || docker build -q -t homeframe-emulator-tv -f tv-app/build-env/Dockerfile.emulator-tv tv-app/build-env >/dev/null

APK="${APK:-}"
if [ -z "$APK" ]; then
  APK="tv-app/app/build/outputs/apk/direct/debug/app-direct-debug.apk"
  docker volume create homeframe-tv-kid-time-gradle >/dev/null
  docker run --rm --cpus="${CI_CPUS:-3}" -v "$ROOT/tv-app:/src" -v homeframe-tv-kid-time-gradle:/home/gradle/.gradle \
    -e GRADLE_USER_HOME=/home/gradle/.gradle -w /src homeframe-android \
    gradle --no-daemon -q --max-workers=2 :app:assembleDirectDebug
fi
[ -f "$APK" ] || { echo "tv-kid-time: no APK at $APK" >&2; exit 2; }
cp "$APK" "$OUT/tv.apk"
cp ios-app/tools/tv-standin.py tv-app/scripts/kid-time-steps.sh "$OUT/"

EMU="hf-tv-kid-time-$$"
cleanup() { docker rm -f "$EMU" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker run -d --name "$EMU" --label homelab.ephemeral=true --device /dev/kvm --network none \
  --cpus="${CI_CPUS:-3}" -v "$OUT:/out" homeframe-emulator-tv sh -c '
    adb start-server >/dev/null 2>&1
    /opt/android-sdk/emulator/emulator -avd tv -no-window -no-audio -no-boot-anim -no-snapshot \
      -gpu swiftshader_indirect -memory 3072 -cores 2 -accel on >/out/emulator.log 2>&1 &
    sleep infinity' >/dev/null
rc=0
docker exec "$EMU" sh /out/kid-time-steps.sh || rc=$?
docker exec "$EMU" sh -c 'adb logcat -d >/out/logcat.txt 2>/dev/null; chown -R '"$(id -u):$(id -g)"' /out' || true
cat "$OUT/checks.txt" 2>/dev/null || true
exit $rc
