#!/usr/bin/env bash
# Build a preview with an ephemeral local test certificate.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
jar="${ANDROID_JAR:-$sdk/platforms/android-35/android.jar}"
tools="${ANDROID_BUILD_TOOLS:-$sdk/build-tools/35.0.0}"
[[ -f "$jar" && -x "$tools/aapt2" ]] || { echo 'Set ANDROID_HOME or ANDROID_JAR and ANDROID_BUILD_TOOLS.' >&2; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
mkdir -p build "$work"/{classes,gen,dex}
# Keep the launcher and in-app portrait in sync with the shared Dori artwork.
cp -R res "$work/res"
mkdir -p "$work/res/drawable-nodpi"
cp ../../src/contextdock/icon-512.png "$work/res/drawable-nodpi/dori.png"
"$tools/aapt2" compile --no-crunch --dir "$work/res" -o "$work/res.zip"
"$tools/aapt2" link -I "$jar" --manifest AndroidManifest.xml --java "$work/gen" \
  -o "$work/app.apk" "$work/res.zip"
java -m jdk.compiler/com.sun.tools.javac.Main -parameters -source 8 -target 8 -Xlint:-options -bootclasspath "$jar:$tools/core-lambda-stubs.jar" -encoding UTF-8 \
  -classpath "$jar" -proc:none -d "$work/classes" src/io/github/yangjiashu/contextdock/*.java \
  "$work/gen"/io/github/yangjiashu/contextdock/*.java
(cd "$work/classes" && zip -qr "$work/app.jar" io)
"$tools/d8" --min-api 26 --lib "$jar" --output "$work/dex" "$work/app.jar"
(cd "$work/dex" && zip -q "$work/app.apk" classes*.dex)
"$tools/zipalign" -f -p 4 "$work/app.apk" "$work/aligned.apk"
export CD_TEST_PASSWORD
CD_TEST_PASSWORD="$(openssl rand -hex 24)"
keytool -genkeypair -storetype PKCS12 -keystore "$work/preview.p12" \
  -storepass:env CD_TEST_PASSWORD -alias preview -keyalg RSA -keysize 3072 \
  -validity 3650 -dname "CN=ContextDock Local Test Only"
"$tools/apksigner" sign --ks "$work/preview.p12" --ks-pass env:CD_TEST_PASSWORD \
  --v4-signing-enabled false --out "$work/test.apk" "$work/aligned.apk"
"$tools/apksigner" verify --verbose --print-certs "$work/test.apk"
"$tools/zipalign" -c 4 "$work/test.apk"
# Name the download from its signed manifest. A stale version or package ID must
# fail the build instead of publishing a mislabeled APK.
badging="$("$tools/aapt2" dump badging "$work/test.apk")"
identity="^package: name='io[.]github[.]yangjiashu[.]contextdock' versionCode='([0-9]+)' versionName='([0-9]+)[.]([0-9]+)[.]([0-9]+)'"
[[ "$badging" =~ $identity ]] || { echo 'Unexpected Android package identity.' >&2; exit 1; }
code="${BASH_REMATCH[1]}"
version="${BASH_REMATCH[2]}.${BASH_REMATCH[3]}.${BASH_REMATCH[4]}"
expected=$((10#${BASH_REMATCH[2]} * 10000 + 10#${BASH_REMATCH[3]} * 100 + 10#${BASH_REMATCH[4]}))
[[ "$code" == "$expected" ]] || { echo "Expected Android versionCode $expected for $version." >&2; exit 1; }
out="$PWD/build/ContextDock-$version-android-test.apk"
cp "$work/test.apk" "$out"
sha256sum "$out"
