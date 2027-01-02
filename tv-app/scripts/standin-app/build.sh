#!/bin/sh
# Builds the stand-in "show" (#364) without Gradle, inside the homeframe-android image:
#   sh build.sh SOURCE-DIR OUT.apk
set -eu
SRC="$1"; OUT="$2"; W="$(mktemp -d)"
TOOLS="$(ls -d /opt/android-sdk/build-tools/* | sort -V | tail -n 1)"
JAR="$(ls -d /opt/android-sdk/platforms/android-*/android.jar | sort -V | tail -n 1)"
"$TOOLS/aapt2" link -I "$JAR" --manifest "$SRC/AndroidManifest.xml" -o "$W/a.apk"
javac -nowarn --release 11 -classpath "$JAR" -d "$W/classes" $(find "$SRC/src" -name '*.java') 2>/dev/null \
  || javac --release 11 -classpath "$JAR" -d "$W/classes" $(find "$SRC/src" -name '*.java')
"$TOOLS/d8" --lib "$JAR" --min-api 28 --output "$W" $(find "$W/classes" -name '*.class')
python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1], "a").write(sys.argv[2], "classes.dex")' "$W/a.apk" "$W/classes.dex" 2>/dev/null \
  || (cd "$W" && jar uf a.apk classes.dex)
"$TOOLS/zipalign" -f 4 "$W/a.apk" "$W/b.apk"
keytool -genkeypair -keystore "$W/k" -storepass standin -keypass standin -alias a -keyalg RSA -validity 10000 -dname CN=standin >/dev/null 2>&1
"$TOOLS/apksigner" sign --ks "$W/k" --ks-pass pass:standin --out "$OUT" "$W/b.apk"
rm -rf "$W"
