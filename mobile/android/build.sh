#!/usr/bin/env bash
# Default to a disposable preview only when no publisher material is present.
set +x
set -euo pipefail
umask 077
cd "$(dirname "$0")"
fail() { echo "$1" >&2; exit 1; }

mode=test
if (( $# )); then
  [[ $# == 1 && "$1" == --release ]] || fail 'Usage: bash build.sh [--release]'
  mode=release
fi
# Do not pass credentials to compilation, packaging or verification tools.
for name in CD_ANDROID_KEYSTORE_B64 CD_ANDROID_KEYSTORE_PATH CD_ANDROID_STORE_PASSWORD \
  CD_ANDROID_KEY_PASSWORD CD_ANDROID_KEY_ALIAS CD_ANDROID_CERT_SHA256; do
  export -n "$name"
  [[ "$mode" == release || -z "${!name:-}" ]] || fail 'Publisher credentials require --release.'
done

package=io.github.yangjiashu.contextdock
link_args=()
if [[ "$mode" == release ]]; then
  [[ -n "${CD_ANDROID_STORE_PASSWORD:-}" && -n "${CD_ANDROID_KEY_ALIAS:-}" ]] ||
    fail 'Release signing requires a store password and key alias.'
  [[ -n "${CD_ANDROID_KEYSTORE_PATH:-}" && -z "${CD_ANDROID_KEYSTORE_B64:-}" ||
     -z "${CD_ANDROID_KEYSTORE_PATH:-}" && -n "${CD_ANDROID_KEYSTORE_B64:-}" ]] ||
    fail 'Supply exactly one of CD_ANDROID_KEYSTORE_PATH and CD_ANDROID_KEYSTORE_B64.'
  pin="${CD_ANDROID_CERT_SHA256:-}"
  [[ "$pin" =~ ^[[:xdigit:]]{64}$ || "$pin" =~ ^([[:xdigit:]]{2}:){31}[[:xdigit:]]{2}$ ]] ||
    fail 'Set CD_ANDROID_CERT_SHA256 to the expected signing certificate SHA-256.'
  pin="${pin//:/}"
  pin="${pin,,}"
  package+=.release
  link_args+=(--rename-manifest-package "$package")
fi

sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
jar="${ANDROID_JAR:-$sdk/platforms/android-35/android.jar}"
tools="${ANDROID_BUILD_TOOLS:-$sdk/build-tools/35.0.0}"
[[ -f "$jar" && -x "$tools/aapt2" ]] || fail 'Set ANDROID_HOME or ANDROID_JAR and ANDROID_BUILD_TOOLS.'
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
if [[ "$mode" == release ]]; then
  if [[ -n "${CD_ANDROID_KEYSTORE_B64:-}" ]]; then
    store="$work/release.keystore"
    printf '%s' "$CD_ANDROID_KEYSTORE_B64" | base64 --decode >"$store" 2>/dev/null ||
      fail 'Invalid Android keystore encoding.'
    unset CD_ANDROID_KEYSTORE_B64
  else
    store="$CD_ANDROID_KEYSTORE_PATH"
    [[ "$store" == /* && -f "$store" && -r "$store" ]] || fail 'Use a readable absolute keystore path.'
  fi
  # Check the intended identity before using the private key.
  CD_ANDROID_STORE_PASSWORD="$CD_ANDROID_STORE_PASSWORD" keytool -exportcert \
    -keystore "$store" -storepass:env CD_ANDROID_STORE_PASSWORD -alias "$CD_ANDROID_KEY_ALIAS" \
    >"$work/certificate.der" 2>/dev/null || fail 'Cannot read the selected Android signing certificate.'
  digest="$(sha256sum "$work/certificate.der")"
  [[ "${digest%% *}" == "$pin" ]] || fail 'Android signing certificate does not match the expected SHA-256.'
fi

mkdir -p build "$work"/{classes,gen,dex}
# Keep the launcher and in-app portrait in sync with the shared Dori artwork.
cp -R res "$work/res"
mkdir -p "$work/res/drawable-nodpi"
cp ../../src/contextdock/wordmark.png "$work/res/drawable-nodpi/wordmark.png"
cp ../../src/contextdock/icon-512.png "$work/res/drawable-nodpi/dori.png"
"$tools/aapt2" compile --no-crunch --dir "$work/res" -o "$work/res.zip"
"$tools/aapt2" link -I "$jar" --manifest AndroidManifest.xml --java "$work/gen" \
  "${link_args[@]}" -o "$work/app.apk" "$work/res.zip"
java -m jdk.compiler/com.sun.tools.javac.Main -parameters -source 8 -target 8 -Xlint:-options -bootclasspath "$jar:$tools/core-lambda-stubs.jar" -encoding UTF-8 \
  -classpath "$jar" -proc:none -d "$work/classes" src/io/github/yangjiashu/contextdock/*.java \
  "$work/gen"/io/github/yangjiashu/contextdock/*.java
(cd "$work/classes" && zip -qr "$work/app.jar" io)
"$tools/d8" --min-api 26 --lib "$jar" --output "$work/dex" "$work/app.jar"
(cd "$work/dex" && zip -q "$work/app.apk" classes*.dex)
"$tools/zipalign" -f -p 4 "$work/app.apk" "$work/aligned.apk"

if [[ "$mode" == release ]]; then
  CD_ANDROID_STORE_PASSWORD="$CD_ANDROID_STORE_PASSWORD" \
  CD_ANDROID_KEY_PASSWORD="${CD_ANDROID_KEY_PASSWORD:-$CD_ANDROID_STORE_PASSWORD}" \
    "$tools/apksigner" sign --ks "$store" --ks-key-alias "$CD_ANDROID_KEY_ALIAS" \
      --ks-pass env:CD_ANDROID_STORE_PASSWORD --key-pass env:CD_ANDROID_KEY_PASSWORD \
      --v4-signing-enabled false --out "$work/signed.apk" "$work/aligned.apk" \
      >/dev/null 2>&1 || fail 'Android release signing failed. Check the key and passwords.'
else
  export CD_TEST_PASSWORD
  CD_TEST_PASSWORD="$(openssl rand -hex 24)"
  keytool -genkeypair -storetype PKCS12 -keystore "$work/preview.p12" \
    -storepass:env CD_TEST_PASSWORD -alias preview -keyalg RSA -keysize 3072 \
    -validity 3650 -dname "CN=ContextDock Local Test Only"
  "$tools/apksigner" sign --ks "$work/preview.p12" --ks-pass env:CD_TEST_PASSWORD \
    --v4-signing-enabled false --out "$work/signed.apk" "$work/aligned.apk"
fi

report="$("$tools/apksigner" verify --verbose --print-certs "$work/signed.apk")"
if [[ "$mode" == release ]]; then
  grep -Fxq "Number of signers: 1" <<<"$report" &&
    grep -Fxq "Signer #1 certificate SHA-256 digest: $pin" <<<"$report" ||
    fail 'APK signer does not match the expected Android publisher.'
  if grep -Eiq 'certificate DN: .*CN=(Android Debug|ContextDock Local Test Only)(,|$)' <<<"$report"; then
    fail 'A debug or preview certificate cannot sign the release APK.'
  fi
fi
printf '%s\n' "$report"
"$tools/zipalign" -c 4 "$work/signed.apk"
# Name the download from its signed manifest. A stale version or package ID must
# fail the build instead of publishing a mislabeled APK.
badging="$("$tools/aapt2" dump badging "$work/signed.apk")"
identity="^package: name='([^']+)' versionCode='([0-9]+)' versionName='([0-9]+)[.]([0-9]+)[.]([0-9]+)'"
[[ "$badging" =~ $identity && "${BASH_REMATCH[1]}" == "$package" ]] || fail 'Unexpected Android package identity.'
code="${BASH_REMATCH[2]}"
version="${BASH_REMATCH[3]}.${BASH_REMATCH[4]}.${BASH_REMATCH[5]}"
expected=$((10#${BASH_REMATCH[3]} * 10000 + 10#${BASH_REMATCH[4]} * 100 + 10#${BASH_REMATCH[5]}))
[[ "$code" == "$expected" ]] || fail "Expected Android versionCode $expected for $version."
out="$PWD/build/ContextDock-$version-android-$mode.apk"
mv -fT "$work/signed.apk" "$out"
sha256sum "$out"
