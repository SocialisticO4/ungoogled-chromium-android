#!/usr/bin/env bash
# smoke.sh APK OUT: start the browser in Android 14 on an ARM machine, open pages, take pictures.
# Fails if the browser does not install, crashes, or is not on screen at the end.
# (An emulator on an Intel machine is no use: its Android code cannot call the ARM function Chromium hooks
# into JNI, so every Chromium build crashes there at start.)
set -euo pipefail
apk=$1 out=$2 pkg=org.ungoogled.chromium.stable
mkdir -p "$out"
sudo modprobe binder_linux devices=binder,hwbinder,vndbinder \
  || { echo "FATAL: no binder"; grep -i binder "/boot/config-$(uname -r)" /proc/filesystems; exit 1; }
docker run -d --name android --privileged redroid/redroid:14.0.0_64only-latest \
  androidboot.redroid_width=1080 androidboot.redroid_height=2340 androidboot.redroid_dpi=420 \
  androidboot.redroid_gpu_mode=guest androidboot.use_memfd=true > /dev/null
trap 'docker logs android > "$out/container.log" 2>&1 || true; docker rm -f android > /dev/null' EXIT
sh() { docker exec android sh -c "$1"; }
ready=''
for _ in $(seq 60); do
  [ "$(sh 'getprop sys.boot_completed' 2> /dev/null)" = 1 ] && { ready=1; break; }
  sleep 3
done
[ -n "$ready" ] || { echo "FATAL: Android did not start"; sh 'getprop | grep -E "boot|init.svc" | head -60'; exit 1; }
echo "Android $(sh 'getprop ro.build.version.release'), $(sh 'getprop ro.product.cpu.abilist')"
docker cp "$apk" android:/data/local/tmp/app.apk
sh 'pm install -r /data/local/tmp/app.apk'
sh "pm grant $pkg android.permission.POST_NOTIFICATIONS" || true
sh 'logcat -c'
n=0
show() { # show URL SECONDS
  n=$((n+1))
  sh "am start -W -a android.intent.action.VIEW -d '$1' -p $pkg"
  sleep "$2"
  sh 'screencap -p' > "$out/$n.png"
  sh "pidof $pkg" > /dev/null || { echo "FATAL: not running after $1"; return 1; }
}
rc=0
{ show https://example.com/ 30 && show https://en.wikipedia.org/wiki/Android_version_history 20 \
  && show https://duckduckgo.com/?q=chromium 20; } || rc=1
sh 'logcat -d' > "$out/logcat.txt"
if grep -E "FATAL EXCEPTION|Fatal signal|ANR in $pkg" -A25 "$out/logcat.txt" | grep -q "$pkg"; then
  echo "FATAL: crash in the log"; rc=1
  grep -E 'F DEBUG|F libc|AndroidRuntime|F chromium|E chromium' "$out/logcat.txt" | head -90
fi
sh 'dumpsys activity activities' | grep -m3 -E 'ResumedActivity' | tee "$out/front.txt"
grep -q "$pkg" "$out/front.txt" || { echo "FATAL: not on screen"; rc=1; }
sh "dumpsys package $pkg" | grep -E 'versionName|versionCode|primaryCpuAbi'
# Small copies in the log, so that the pictures can be looked at without downloading the artifact.
if command -v convert > /dev/null || sudo apt-get -qq install -y imagemagick > /dev/null 2>&1; then
  for f in "$out"/*.png; do
    echo "picture $(basename "$f") $(convert "$f" -resize 400x -quality 60 jpg:- | base64 -w0)"
  done
fi
exit $rc
