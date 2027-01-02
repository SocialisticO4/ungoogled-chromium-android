"""checks.py WHAT: one check of the browser over DevTools. Prints what it saw; fails if that is wrong."""
import json
import subprocess
import sys
import time

from cdp import Page, targets

SITE = '172.17.0.1:8000'


def need(ok, what):
    print('ok  ' if ok else 'FAIL', what, flush=True)
    if not ok:
        raise SystemExit(1)


def put_data():
    page = Page(SITE)
    page.js('''(async () => {
      document.cookie = "kept=cookie; max-age=8640000";
      localStorage.setItem("kept", "storage");
      await new Promise((ok, no) => { const r = indexedDB.open("kept", 1);
        r.onupgradeneeded = () => r.result.createObjectStore("s").put("database", "k");
        r.onsuccess = () => { r.result.close(); ok(); }; r.onerror = () => no(r.error); });
    })()''')
    print(page.js('navigator.userAgent'))


def data():
    page = Page(SITE)
    got = page.js('''(async () => ({ agent: navigator.userAgent, cookie: document.cookie, storage: localStorage.getItem("kept"),
      database: await new Promise((ok, no) => { const r = indexedDB.open("kept", 1);
        r.onupgradeneeded = () => { r.transaction.abort(); }; r.onerror = () => ok(null);
        r.onsuccess = () => { const g = r.result.transaction("s").objectStore("s").get("k");
          g.onsuccess = () => ok(g.result); }; }) }))()''')
    print(got)
    need(got['cookie'] == 'kept=cookie' and got['storage'] == 'storage' and got['database'] == 'database',
         'cookie, storage and database are still there')


def tabs():
    print([t['url'] for t in targets()])
    need(any('example.com' in t['url'] for t in targets()), 'the open tab is still there')


def rtc():
    got = Page(SITE).js('''(async () => {
      if (!window.RTCPeerConnection) return { error: "no RTCPeerConnection" };
      const how = { iceServers: [{ urls: "stun:stun.cloudflare.com:3478" }] };
      let a, b; try { a = new RTCPeerConnection(how); b = new RTCPeerConnection(how); } catch (e) { return { error: String(e) }; }
      const seen = [];
      a.onicecandidate = e => { if (e.candidate) { seen.push(e.candidate.candidate); b.addIceCandidate(e.candidate); } };
      b.onicecandidate = e => { if (e.candidate) a.addIceCandidate(e.candidate); };
      const open = new Promise(ok => { b.ondatachannel = e => { e.channel.onmessage = m => ok(m.data); }; });
      const channel = a.createDataChannel("c"); channel.onopen = () => channel.send("hello");
      await a.setLocalDescription(); await b.setRemoteDescription(a.localDescription);
      await b.setLocalDescription(); await a.setRemoteDescription(b.localDescription);
      const got = await Promise.race([open, new Promise(ok => setTimeout(() => ok("nothing"), 15000))]);
      return { got, seen };
    })()''')
    print(got)
    # The two ends sit behind the same router here, which may not pass a message from one to the other.
    # What a call needs is an address the other side can reach; what it must not show is one in the home network.
    kinds = [c.split(' typ ')[1].split()[0] for c in got.get('seen', [])]
    need('srflx' in kinds, 'a site finds a way to this browser for a call')
    need('host' not in kinds and not any(' raddr ' + net in c for c in got['seen'] for net in ('10.', '172.', '192.168.')),
         'it does not see the address in the home network')


def ads():
    page = Page(SITE)
    page.call('Network.enable')
    # The page was opened while the browser was still reading the rules for the first time.
    page.call('Page.reload')
    time.sleep(8)
    got = page.js('''(async () => {
      const load = src => new Promise(ok => { const s = document.createElement("script"); s.src = src;
        s.onload = () => ok("loaded"); s.onerror = () => ok("blocked"); document.head.append(s); });
      const out = {};
      for (const [k, u] of Object.entries({ ad: "https://securepubads.g.doubleclick.net/tag/js/gpt.js",
          tracker: "https://www.google-analytics.com/analytics.js", plain: "https://code.jquery.com/jquery-3.7.1.min.js" }))
        out[k] = await load(u);
      out.hidden = getComputedStyle(document.getElementById("advert")).display;
      out.text = getComputedStyle(document.querySelector("p")).display;
      return out;
    })()''')
    reasons = [e['params'].get('blockedReason') for e in page.events if e['method'] == 'Network.loadingFailed']
    print(got, reasons)
    need(got == {'ad': 'blocked', 'tracker': 'blocked', 'plain': 'loaded', 'hidden': 'none', 'text': 'block'},
         'ads and trackers are blocked, the rest is not')


def extension():
    need(Page(SITE).js('document.documentElement.dataset.extension') == 'works', 'the extension ran on the page')


def video():
    page = Page(SITE)
    print(page.js('''(async () => { const v = document.createElement("video"); v.src = "/video.webm"; v.loop = true;
      v.style.width = "100%"; document.body.prepend(v); window.v = v; window.changes = 0;
      document.addEventListener("visibilitychange", () => window.changes++); await v.play();
      return [v.videoWidth, v.volume]; })()'''))
    time.sleep(3)
    subprocess.run(['docker', 'exec', 'android', 'input', 'keyevent', 'HOME'], check=True)
    time.sleep(5)
    first = page.js('[v.currentTime, v.paused, document.hidden, changes]')
    time.sleep(8)
    second = page.js('[v.currentTime, v.paused, document.hidden, changes]')
    print(first, second)
    need(not second[1] and second[0] != first[0] and not second[2] and not second[3],
         'the video goes on in the background')


if __name__ == '__main__':
    globals()[sys.argv[1]]()
