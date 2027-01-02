#!/usr/bin/env bash
# sign.sh IN.apk OUT.apk: sign with the release key and refuse anything that is not what we mean to publish.
# Needs KEYSTORE_B64, KEYSTORE_PASS and VERSION. The expected certificate is in signer.sha256.
set -euo pipefail
in=$1 out=$2
tools=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)
ks=$(mktemp); trap 'rm -f "$ks"' EXIT
printf '%s' "$KEYSTORE_B64" | base64 -d > "$ks"
"$tools/apksigner" sign --ks "$ks" --ks-key-alias key0 --ks-pass env:KEYSTORE_PASS --key-pass env:KEYSTORE_PASS \
  --v4-signing-enabled false --in "$in" --out "$out"

cert=$("$tools/apksigner" verify --print-certs "$out" | awk '/certificate SHA-256 digest/ && !n++ {print $NF}')
[ "$cert" = "$(cat signer.sha256)" ] || { echo "FATAL: signed with $cert, expected $(cat signer.sha256)"; exit 1; }
dn=$("$tools/apksigner" verify --print-certs "$out" | sed -n 's/^.*certificate DN: //p' | sort -u)
[ "$dn" = 'CN=Ungoogled Chromium Android Builds' ] || { echo "FATAL: unexpected name in the certificate"; exit 1; }
badging=$("$tools/aapt2" dump badging "$out")
grep -q "^package: name='org.ungoogled.chromium.stable' .*versionName='$VERSION'" <<< "$badging" \
  || { echo "FATAL: wrong package or version"; head -1 <<< "$badging"; exit 1; }
if grep -q '^application-debuggable' <<< "$badging"; then echo "FATAL: debuggable build"; exit 1; fi
head -1 <<< "$badging"
