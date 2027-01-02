#!/usr/bin/env bash
# smoke.sh APK OUT: start the browser in Android 14 on an ARM machine, open pages, take pictures.
# Fails if the browser does not install, crashes, or is not on screen at the end.
# (An emulator on an Intel machine is no use: its Android code cannot call the ARM function Chromium hooks
# into JNI, so every Chromium build crashes there at start.)
set -euo pipefail
apk=$1 out=$2 pkg=org.ungoogled.chromium.stable
mkdir -p "$out"
sudo apt-get -qq update
sudo apt-get -qq install -y adb > /dev/null
modinfo binder_linux > /dev/null 2>&1 || sudo apt-get -qq install -y "linux-modules-extra-$(uname -r)" > /dev/null || true
sudo modprobe binder_linux devices=binder,hwbinder,vndbinder \
  || { echo "FATAL: no binder"; grep -i binder "/boot/config-$(uname -r)" /proc/filesystems; exit 1; }
docker run -d --name android --privileged -p 5555:5555 redroid/redroid:14.0.0_64only-latest \
  androidboot.redroid_width=1080 androidboot.redroid_height=2340 androidboot.redroid_dpi=420 \
  androidboot.redroid_gpu_mode=guest androidboot.use_memfd=true > /dev/null
trap 'docker logs android > "$out/container.log" 2>&1 || true; docker rm -f android > /dev/null' EXIT
ready=''
for _ in $(seq 60); do
  adb connect localhost:5555 > /dev/null || true
  [ "$(adb shell getprop sys.boot_completed 2> /dev/null | tr -d '\r')" = 1 ] && { ready=1; break; }
  sleep 3
done
[ -n "$ready" ] || { echo "FATAL: Android did not start"; 
  docker exec android logcat -d | grep -E 'FATAL|F libc|F DEBUG|AndroidRuntime|E Zygote|memfd|ashmem' | head -60; exit 1; }
echo "Android $(adb shell getprop ro.build.version.release), $(adb shell getprop ro.product.cpu.abilist)"
adb install -r "$apk"
adb shell pm grant $pkg android.permission.POST_NOTIFICATIONS || true
adb logcat -c
n=0
show() { # show URL SECONDS
  n=$((n+1))
  adb shell am start -W -a android.intent.action.VIEW -d "'$1'" -p $pkg
  sleep "$2"
  adb exec-out screencap -p > "$out/$n.png"
  adb shell pidof $pkg > /dev/null || { echo "FATAL: not running after $1"; return 1; }
}
rc=0
{ show https://example.com/ 30 && show https://en.wikipedia.org/wiki/Android_version_history 20 \
  && show 'data:text/html,<title>js</title><h1 id=x>no script</h1><script>x.textContent="script "+(6*7)</script>' 8; } || rc=1
adb logcat -d > "$out/logcat.txt"
adb shell uiautomator dump /sdcard/ui.xml > /dev/null && adb pull /sdcard/ui.xml "$out/ui.xml" > /dev/null || true
if grep -E "FATAL EXCEPTION|Fatal signal|ANR in $pkg" -A25 "$out/logcat.txt" | grep -q "$pkg"; then
  echo "FATAL: crash in the log"; rc=1
  grep -E 'F DEBUG|F libc|AndroidRuntime|F chromium|E chromium' "$out/logcat.txt" | head -90
fi
adb shell dumpsys activity activities | grep -m3 -E 'ResumedActivity' | tee "$out/front.txt"
grep -q "$pkg" "$out/front.txt" || { echo "FATAL: not on screen"; rc=1; }
adb shell dumpsys package $pkg | grep -E 'versionName|versionCode|primaryCpuAbi'
exit $rc
