# ungoogled-chromium-android

Ungoogled Chromium for Android, kept up to date automatically. Every six hours this repository looks for a newer
[ungoogled-chromium](https://github.com/ungoogled-software/ungoogled-chromium), moves the Android changes to it, builds it
in the open with GitHub Actions, signs it and publishes it.

It is a community build that continues the work in
[ungoogled-software/ungoogled-chromium-android](https://github.com/ungoogled-software/ungoogled-chromium-android): same
name, same package, same changes. It is based on Chromium, the open source browser. It is not Google Chrome and is not
made or endorsed by Google or by the ungoogled-chromium project.

## Download

* **Most phones:** [ChromePublic_arm64.apk](../../releases/latest/download/ChromePublic_arm64.apk)
* **Older 32-bit phones:** [ChromePublic_arm.apk](../../releases/latest/download/ChromePublic_arm.apk)

Needs Android 10 or later. Apps that install or update it can read [`latest.json`](latest.json): version, links, sizes,
checksums and signing certificate.

**Coming from the ungoogled-software build?** Android only updates an app with a copy signed by the same key, and ours is
different. Export your bookmarks (menu, Bookmarks), uninstall the old copy, install this one, import the bookmarks.
Open tabs, saved passwords, history and site logins on the phone are lost with the old copy. This is needed once.

**What this build adds:**

* **Ads and trackers are blocked** on all sites, without an extension. The rules are
  [EasyList and EasyPrivacy](https://easylist.to/), taken fresh for every build. To turn it off for one site, tap the icon
  left of the address, then Permissions, Ads. For all sites: Settings, Site settings, Ads and trackers.
  Ads that a site serves like its own content, such as those in YouTube videos, need an extension like uBlock Origin.
* **Video calls work.** Sites see only the address that they see anyway, not the ones in your home network.
* **Dark websites:** Settings, Theme, "Apply dark theme to sites, when possible". It is off until you tick it, and can
  be turned off for single sites in the menu.
* **Videos keep playing in the background** once `chrome://flags/#background-video-playback` is enabled.

**What does not work:** signing in to a Google account in the browser, Google sync, and casting, because every
Google service is removed.

### Check a download

```
gh attestation verify ChromePublic_arm64.apk --repo OWNER/REPOSITORY   # as in this page's address
apksigner verify --print-certs ChromePublic_arm64.apk   # must match signer.sha256
```

## How updates work

`.github/workflows/update.yml` does the work:

1. **Plan** compares the newest ungoogled-chromium tag with `.build_config`, and `.build_config` with `latest.json`.
2. **Port** moves `patches/` to the new version with three-way merges (`tools/port.py`) and commits the result.
3. **Build** compiles each architecture. That takes longer than one job may run, so up to eight jobs hand the tree on.
4. **Try** puts the last release on Android 14 on an ARM machine, updates it to the new build, and checks that cookies, site
   data and open tabs are still there, that ads are blocked and other files are not, that calls, an extension and
   background video work, and that nothing crashed. It does this for the 64-bit and the 32-bit APK (`tools/smoke`).
5. **Publish** signs the APKs, checks package, version and certificate, and that the version code is higher than the last one, and creates the release. Only this job can see
   the signing key.

If GitHub loses a machine in the middle of a build, `retry.yml` lets the unfinished part run again, up to three times.
If a change cannot be moved automatically or a build fails, the last release stays and an issue labelled
`needs-attention` says what stopped. This mostly happens when a new major version rewrites code we change. To fix it, run
`tools/port.py start`, resolve the conflict in the Chromium checkout, `git add`, then `tools/port.py continue` and `export`.

See [CHANGELOG](CHANGELOG.md) for what changed.

## Content Overview

* [Objectives](#objectives)
* [Differences from ungoogled-chromium](#differences-from-ungoogled-chromium)
* [Limitations](#limitations)
* [Platforms and Versions](#platforms-and-versions)
* [Building Instructions](#building-instructions)
* [Reporting and Contributing](#reporting-and-contributing)
* [Extensions](#extensions)
* [Credits](#credits)
* [Related Projects](#related-projects)
* [License](#license)

## Objectives

In descending order of significance (i.e. most important objective first):

1. **ungoogled-chromium is Google Chromium, sans dependency on Google web services**.
2. **ungoogled-chromium retains the default Chromium experience as closely as possible**. Unlike other Chromium forks that have their own visions of a web browser, ungoogled-chromium is essentially a drop-in replacement for Chromium.
3. **ungoogled-chromium features tweaks to enhance privacy, control, and transparency**. However, almost all of these features must be manually activated or enabled. For more details, see [Feature Overview](https://github.com/ungoogled-software/ungoogled-chromium#feature-overview).

## Differences from ungoogled-chromium

*These are the differences between a Linux build of ungoogled-chromium and ungoogled-chromium-android.*

* Disable/Remove Android specific functionalities:
   * Contextual search
   * Home page, off by default
   * Location, falling back to the system provider
   * New Tab Page suggested sites
   * Offline indicator
   * Safe Browsing, compiled out along with its lookups
   * Terms-of-Service prompt and metrics opt-out
   * Unnecessary account permissions
* Android specific enhancements:
   * Add flag to always send `save-data` in header
   * Add flag to clear browsing data on exit
   * Add flag to disable WebRTC. This build leaves WebRTC on and hides local addresses.
   * Add flag to keep videos playing in the background
   * Block ads and trackers on all sites with Chromium's own subresource filter
   * Show the switch for dark websites
   * Rename the package to `org.ungoogled.chromium.stable`, so it can be installed alongside Chrome
* Borrowed from Bromite:
   * Always incognito mode
   * Disable DRM media preprovisioning which leaks connections
   * Disable updater pings
   * DNS-over-https where the network supports it
   * Restore the flag to disable the pull-to-refresh effect
   * WebGL flag
* Borrowed from Cromite:
   * Bookmark import/export options
   * Clear open tabs between sessions
   * Exit menu item
   * Force tablet UI
   * Proxy configuration
* Borrowed from Vanadium:
   * Ask before playing protected media
   * Disable article suggestions, background sync and sensor access
   * Disable autofill server communication
   * Disable media router and media remoting
   * Disable metrics
   * Disable seed-based field trials, variations fetching and WebView variations
   * Disable showing popular sites
   * Disable the first run welcome page
   * Disable using Play services fonts
   * Enable split cache and strict site isolation
   * Various compiling time enhancements
* All Google play and Google service related blobs are removed. This includes Firebase, GCM (Google Cloud Messaging), GMS (Google Mobile Services) and bridge to Google Play.
* Releases are built for `arm` and `arm64`. There is no `x86` or `x64` build, and no WebView.

## Limitations

The enhancements included in ungoogled-chromium **are not to be considered useful for journalists, people living in countries with freedom limitations, and those who are facing government-level adversaries**. Please look at tools specifically developed for these purposes, for example [Tor Browser](https://www.torproject.org/download/) in such cases.

## Platforms and Versions

Pre-built apks are named as `{BUILD_TARGET}_{CPU_ARCH}.apk`, where:
* `{BUILD_TARGET}` is `ChromePublic` (previously `ChromeModernPublic` from previous maintainer wchen342), for API >= 29 (Android 10), browser only.
* `{CPU_ARCH}` is one of `arm` (armeabi-v7a), `arm64` (arm64-v8a).
* The [ungoogled-chromium wiki](https://ungoogled-software.github.io/ungoogled-chromium-wiki/), [Cromite documentation](https://github.com/uazo/cromite/tree/master/docs), [Vanadium](https://github.com/GrapheneOS/Vanadium) and the [Bromite wiki](https://github.com/bromite/bromite/wiki) can also be helpful.

## Building Instructions
*This build uses the SDK/NDK/JDK from the gclient checkout. [Android rebuilds](https://github.com/wchen342/android-rebuilds), used by earlier versions, is no longer maintained.*

* Clone this repository
* Make sure you have enough disk space and memory to build chromium
* enter repo directory and run `./build.sh --arch arm64 --target chrome_apk_target`.

Build time dependencies:

<details>
  <summary>required packages</summary>

  **Debian**

  ```
      bison
      bzip2
      clang
      curl
      default-jdk
      file
      flex
      git
      gnupg2
      gperf
      lib32gcc-s1
      lib32stdc++6
      libc6-dev-i386
      libc6-i386
      libdbus-1-dev
      libdrm-dev
      libexpat1-dev
      libglib2.0-dev
      libkrb5-dev
      libnss3-dev
      libxkbcommon-dev
      lld
      llvm
      lsb-release
      make
      nodejs
      npm
      patch
      perl
      python3
      rsync
      tar
      unzip
      uuid-dev
      wget
      yasm
  ```

  **Fedora**

  ```
      bison
      bzip2
      clang
      curl
      dbus-devel
      expat-devel
      file
      flex
      git
      glib2-devel
      glibc-devel.i686
      glibc.i686
      gnupg2
      gperf
      java-latest-openjdk-devel
      krb5-devel
      libdrm-devel
      libgcc.i686
      libstdc++.i686
      libuuid-devel
      libxkbcommon-devel
      lld
      llvm
      make
      nodejs
      npm
      nss-devel
      patch
      perl
      python3
      redhat-lsb-core
      rsync
      tar
      unzip
      wget
      yasm
  ```

  **Arch**

  ```
      bison
      bzip2
      clang
      curl
      dbus
      expat
      file
      flex
      git
      glib2
      gnupg
      gperf
      jdk-openjdk
      krb5
      lib32-gcc-libs
      lib32-glibc
      libdrm
      libxkbcommon
      lld
      llvm
      lsb-release
      make
      nodejs
      npm
      nss
      patch
      perl
      python
      rsync
      tar
      unzip
      util-linux
      wget
      yasm
  ```

  The `lib32-*` packages require the `multilib` repository, which is disabled by default —
  uncomment the `[multilib]` section in `/etc/pacman.conf` and run `pacman -Sy` first.
</details>

*Builds are untested on other distros besides Debian.*

For a more customized building process, see building instructions from [the original repo](https://github.com/ungoogled-software/ungoogled-chromium/blob/master/docs/building.md) or [Cromite](https://github.com/uazo/cromite/blob/master/docs/HOW_TO_BUILD.md).

## Reporting and Contributing

* For reporting issues and contacting, see [SUPPORT](SUPPORT.md)
* Bug reports and code contributions are welcomed.

## Extensions

Extensions are installed from a `.crx` file:

1. Download the `.crx` file. A tap on a link to one only saves it.
2. Open `chrome://extensions`, turn on "Developer mode" and tap "load .crx". Android may ask about the camera, which this
   does not need. Choose the file.
3. The extension arrives switched off. Turn its switch on and tap "Re-enable".

Support is experimental: many extensions were written for a desktop window and some do not work on a phone. uBlock Origin 1.78.2
was tried this way on Android 14: it blocks requests and hides ads, also after a restart.

## Credits

* [ungoogled-chromium-android](https://github.com/ungoogled-software/ungoogled-chromium-android), its maintainers and contributors
* [The Chromium Project](https://www.chromium.org/)
* [ungoogled-chromium](https://github.com/ungoogled-software/ungoogled-chromium)
* [xsmile's fork](https://github.com/xsmile/ungoogled-chromium/tree/android)
* [Bromite](https://github.com/bromite/bromite)
* [Cromite](https://github.com/uazo/cromite)
* [Vanadium](https://github.com/GrapheneOS/Vanadium)
* [Unobtainium](https://gitlab.com/thermatk/Unobtainium)
* [Kiwi Browser](https://github.com/kiwibrowser)
* [dvalter's patches](https://github.com/dvalter/chromium-android-ext-dev)

## Related Projects

* [Cromite](https://github.com/uazo/cromite) (Bromite successor)
* [Vanadium](https://github.com/GrapheneOS/Vanadium) (Browser for GrapheneOS)
* [Bromite](https://github.com/bromite/bromite) (Discontinued Android build)

## License

See [LICENSE](LICENSE.md).

---

Claude was used to build the automation in this repository and to move the patches to new versions.
