#!/usr/bin/env bash
# smoke.sh OLD_APK NEW_APK OUT: put OLD on Android 14 on an ARM machine, use it, update it to NEW, and check NEW.
# Both are signed with a key made for the test, so that Android takes one as an update of the other.
# (An emulator on an Intel machine is no use: its Android code cannot call the ARM function Chromium hooks
# into JNI, so every Chromium build crashes there at start.)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
old=$1 new=$2 out=$3 pkg=org.ungoogled.chromium.stable
image=${ANDROID_IMAGE:-redroid/redroid:14.0.0_64only-latest}
mkdir -p "$out" work
sudo modprobe binder_linux devices=binder,hwbinder,vndbinder \
  || { echo "FATAL: no binder"; grep -i binder "/boot/config-$(uname -r)" /proc/filesystems; exit 1; }

[ -f work/key.p12 ] || keytool -genkeypair -keystore work/key.p12 -storetype PKCS12 -storepass android -alias k \
  -keyalg RSA -keysize 2048 -validity 30 -dname CN=Test 2> /dev/null
for which in old new; do
  apksigner sign --ks work/key.p12 --ks-pass pass:android --v4-signing-enabled false \
    --out "work/$which.apk" "${!which}"
done

cp -r "$here/site" work/
[ -f work/site/video.webm ] || ffmpeg -v error -f lavfi -i testsrc=size=640x360:rate=25 -f lavfi -i sine=440 -t 60 \
  -c:v libvpx -b:v 300k -c:a libopus work/site/video.webm
python3 -m http.server 8000 --directory work/site > "$out/server.log" 2>&1 &
server=$!
docker run -d --name android --privileged "$image" \
  androidboot.redroid_width=1080 androidboot.redroid_height=2340 androidboot.redroid_dpi=420 \
  androidboot.redroid_gpu_mode=guest androidboot.use_memfd=true > /dev/null
trap 'docker logs android > "$out/container.log" 2>&1 || true; docker rm -f android > /dev/null; kill $server; sudo pkill -x socat || true' EXIT
sh() { docker exec android sh -c "$1"; }
ready=''
for _ in $(seq 60); do
  [ "$(sh 'getprop sys.boot_completed' 2> /dev/null)" = 1 ] && { ready=1; break; }
  sleep 3
done
[ -n "$ready" ] || { echo "FATAL: Android did not start"; sh 'getprop | grep -E "boot|init.svc" | head -60'; exit 1; }
echo "Android $(sh 'getprop ro.build.version.release'), $(sh 'getprop ro.product.cpu.abilist')"

# DevTools listens on an abstract socket inside the container's network.
sudo nsenter -t "$(docker inspect -f '{{.State.Pid}}' android)" -n true
sudo socat TCP-LISTEN:9222,bind=127.0.0.1,fork,reuseaddr \
  EXEC:"nsenter -t $(docker inspect -f '{{.State.Pid}}' android) -n socat STDIO ABSTRACT-CONNECT\:chrome_devtools_remote" 2> "$out/socat.log" &

failed=()
check() { echo "== $1"; python3 "$here/checks.py" "$1" || failed+=("$1"); }
options() { # options SWITCHES: start the browser anew with these
  sh "am force-stop $pkg; echo '_ --disable-fre $1' > /data/local/tmp/chrome-command-line; am set-debug-app --persistent $pkg"
}
install() {
  docker cp "$1" android:/data/local/tmp/app.apk
  sh 'pm install -r /data/local/tmp/app.apk'
  sh "pm grant $pkg android.permission.POST_NOTIFICATIONS" || true
  sh "dumpsys package $pkg" | grep -E 'versionName|versionCode|primaryCpuAbi'
}
n=0
show() { # show URL SECONDS
  n=$((n+1))
  sh "am start -W -a android.intent.action.VIEW -d '$1' -p $pkg" | grep -E 'Status|TotalTime'
  sleep "$2"
  picture
}
picture() { sh 'screencap -p' > "$out/$n${1:-}.png"; sh "pidof $pkg" > /dev/null || { echo "FATAL: not running"; failed+=(running); }; }

echo "=== before the update"
install work/old.apk
options ''
show https://example.com/ 25
show http://172.17.0.1:8000/ 8
check put_data
sleep 35  # the profile is written to disk every 30 seconds
sh 'input keyevent HOME'; sleep 5

echo "=== after the update"
sh 'logcat -c'
options ''
install work/new.apk
show http://172.17.0.1:8000/?2 25
check data
check tabs
check rtc
sleep 20
check ads
picture -ads
show https://en.wikipedia.org/wiki/Android_version_history 20
show https://duckduckgo.com/?q=chromium 20

echo "=== settings"
settings() { # settings FRAGMENT: show a page of the settings
  sh "am start -W -n $pkg/org.chromium.chrome.browser.settings.SettingsActivity --es show_fragment $1" | grep Status
  sleep 5; picture "-${1##*.}"
}
tap() { # tap TEXT: scroll to it and tap it
  local at=''
  for _ in 1 2 3 4 5 6; do
    sh 'uiautomator dump /data/local/tmp/ui.xml' > /dev/null 2>&1 || true
    at=$(sh 'cat /data/local/tmp/ui.xml' | python3 -c "
import re, sys
m = re.search(r'text=\"' + re.escape(sys.argv[1]) + r'\"[^>]*bounds=\"\[(\d+),(\d+)\]\[(\d+),(\d+)\]', sys.stdin.read())
if m: a, b, c, d = map(int, m.groups()); print((a + c) // 2, (b + d) // 2)" "$1")
    [ -n "$at" ] && { sh "input tap $at"; sleep 3; return 0; }
    sh 'input swipe 540 1700 540 700 400'; sleep 2
  done
  echo "FAIL there is no \"$1\" on the screen"; failed+=("$1")
}
settings org.chromium.chrome.browser.night_mode.settings.ThemeSettingsFragment
settings org.chromium.components.browser_ui.site_settings.SiteSettings
tap 'Ads and trackers'
picture -ads-setting

echo "=== an extension and background video"
docker cp "$here/extension" android:/data/local/tmp/extension
sh 'chmod -R a+rX /data/local/tmp/extension'
options '--load-extension=/data/local/tmp/extension --disable-features=DisableLoadExtensionCommandLineSwitch --enable-features=BackgroundVideoPlayback'
show http://172.17.0.1:8000/?3 15
check extension
check video
sh "am start -W -n \$(cmd package resolve-activity --brief $pkg | tail -1)" > /dev/null; sleep 4; picture -video

sh 'logcat -d' > "$out/logcat.txt"
if grep -E "FATAL EXCEPTION|Fatal signal|ANR in $pkg" -A25 "$out/logcat.txt" | grep -q "$pkg"; then
  echo "FATAL: crash in the log"; failed+=(crash)
  grep -E 'F DEBUG|F libc|AndroidRuntime|F chromium|E chromium' "$out/logcat.txt" | head -90
fi
sh 'dumpsys activity activities' | grep -m3 -E 'ResumedActivity' | tee "$out/front.txt"
grep -q "$pkg" "$out/front.txt" || { echo "FATAL: not on screen"; failed+=(screen); }
# Small copies in the log, so that the pictures can be looked at without downloading the artifact.
for f in "$out"/*.png; do
  echo "picture $(basename "$f") $(convert "$f" -resize 400x -quality 60 jpg:- | base64 -w0)"
done
[ ${#failed[@]} -eq 0 ] || { echo "FAILED: ${failed[*]}"; exit 1; }
echo "all checks passed"
