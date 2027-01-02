#!/usr/bin/env bash
# smoke.sh APK OUT: start the browser on an emulator that translates ARM code, open pages, take pictures.
# Fails if the browser does not install, crashes, or is not on screen at the end.
set -euo pipefail
apk=$1 out=$2 pkg=org.ungoogled.chromium.stable
mkdir -p "$out"
echo "largest files:"; unzip -lv "$apk" | sort -k3 -rn | awk 'NR<=25'
image='system-images;android-34;google_apis;x86_64'
export ANDROID_AVD_HOME="$HOME/.android/avd"; mkdir -p "$ANDROID_AVD_HOME"
sdk="$ANDROID_HOME/cmdline-tools/latest/bin"
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm.rules
sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=kvm
yes | "$sdk/sdkmanager" --install emulator platform-tools "$image" | tail -3 || true
df -h / | tail -1; ls -l /dev/kvm
echo no | "$sdk/avdmanager" create avd -n smoke -k "$image" -d pixel_6 --force
"$ANDROID_HOME/emulator/emulator" -avd smoke -no-window -no-audio -no-boot-anim -no-snapshot -memory 4096 -cores 4 \
  -partition-size 6144 -gpu swiftshader_indirect > "$out/emulator.log" 2>&1 &
adb=$ANDROID_HOME/platform-tools/adb
sleep 20
kill -0 $! 2>/dev/null || { echo "FATAL: the emulator did not start"; cat "$out/emulator.log"; exit 1; }
timeout 400 "$adb" wait-for-device shell 'while [ -z "$(getprop sys.boot_completed)" ]; do sleep 2; done' \
  || { echo "FATAL: the emulator did not finish starting"; tail -40 "$out/emulator.log"; exit 1; }
echo "ABIs: $("$adb" shell getprop ro.product.cpu.abilist)"
"$adb" shell settings put global hide_error_dialogs 0
"$adb" install -r "$apk"
"$adb" shell pm grant $pkg android.permission.POST_NOTIFICATIONS || true
"$adb" logcat -c
n=0
show() { # show URL SECONDS
  n=$((n+1))
  "$adb" shell am start -W -a android.intent.action.VIEW -d "'$1'" -p $pkg
  sleep "$2"
  "$adb" exec-out screencap -p > "$out/$n.png"
  "$adb" shell pidof $pkg > /dev/null || { echo "FATAL: not running after $1"; return 1; }
}
rc=0
{ show https://example.com/ 60 && show https://en.wikipedia.org/wiki/Android 30 && show chrome://version 15 \
  && show chrome://extensions 15; } || rc=1
"$adb" logcat -d > "$out/logcat.txt"
if grep -E "FATAL EXCEPTION|Fatal signal|ANR in $pkg" -A25 "$out/logcat.txt" | grep -q "$pkg"; then
  echo "FATAL: crash in the log"; rc=1
  grep -E 'F DEBUG|F libc|AndroidRuntime|F chromium|E chromium' "$out/logcat.txt" | head -90
fi
"$adb" shell dumpsys activity activities | grep -m3 -E 'ResumedActivity' | tee "$out/front.txt"
grep -q "$pkg" "$out/front.txt" || { echo "FATAL: not on screen"; rc=1; }
"$adb" shell dumpsys package $pkg | grep -E 'versionName|versionCode|primaryCpuAbi'
"$adb" emu kill || true
exit $rc
