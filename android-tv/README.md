# Tap Dance for Android TV

The tap dance player on the TV, driven by the remote. It shows the same page as `tapdance gui`
(`tapdance/gui/static/`, copied into the APK at build time) inside a full-screen WebView. The
page's requests (`api/library`, `api/session`, `api/script`, `audio`) are answered on the device
by `LocalApi.java` from the song folders, so nothing goes over the network.

Built for an NVIDIA Shield TV 2019 (Android 11), tested on Android TV 11 emulators (720p, 1080p, 4K).
It should also run on other Android TVs from Android 7 on.

## Songs

A song is a folder with the audio and its `*.tap.json` scripts, as written by `tapdance export`.
The app looks for song folders in:

| where | how songs get there |
|---|---|
| `/sdcard/TapDance/` | `tapdance export <song> --adb` (needs *All files access*, which the export grants) |
| `Android/data/io.github.eduardoalmeida.tapdance.tv/files/songs/` | the app's own folder, e.g. a file manager |
| a folder you pick (**Add a folder…**) | USB drives; shown only if the TV has the system folder picker |

Up to three subfolder levels are searched. **Rescan** reloads the list.

## Remote

| where | key | does |
|---|---|---|
| song list | ▲ ▼, OK | choose, open |
| player | OK | play / pause |
| | ◀ ▶ | previous / next step |
| | ▲ | previous phrase |
| | ▼ | go to the controls (speed, level, loop, tap sounds, volumes) |
| controls | ◀ ▶ ▲ ▼, OK | move, press; ▲ from the top row goes back |
| anywhere | ⏯ ⏪ ⏩ | play / pause, previous / next phrase |
| | Back | controls → player → song list → exit |

## Screens

The page is laid out at 960×540 CSS pixels on every TV (720p, 1080p, 4K, any density) and scaled to
fit. The canvas draws at the screen's real resolution (up to 3840 px wide). If frames get slow while
playing, it lowers the render resolution step by step. The log shows what it uses:

```
adb logcat -s TapDance
... web: display 960x540 css @2x, canvas 1644x822 (render scale 1.00)
```

Android TV usually composes apps at 1920×1080 even on a 4K screen, and the TV upscales the result.

## Build and install

Needs JDK 17 and the Android SDK (platform 34). From this folder:

```
gradlew assembleDebug                      # -> app/build/outputs/apk/debug/app-debug.apk
adb connect <shield-ip>:5555               # Shield: Settings > Device preferences > Developer options > Network debugging
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

`local.properties` (not in git) points to the SDK: `sdk.dir=D\:\\Tools\\Android\\SDK`.

The app targets SDK 34: Play Protect blocks side-loaded apps built for old Android versions
("Unsafe app blocked"). On Android 11 and newer it reads `/sdcard/TapDance` with *All files access*
(`MANAGE_EXTERNAL_STORAGE`). `tapdance export --adb` grants it after copying a song; by hand:

```
adb shell appops set --uid io.github.eduardoalmeida.tapdance.tv MANAGE_EXTERNAL_STORAGE allow
```

If it is missing, the app opens the settings screen for it (when the TV has one), and the song list
shows that command.

`make_banner.py` redraws the launcher banner (`res/drawable-xhdpi/banner.png`).

## Testing without a TV

```
sdkmanager "system-images;android-30;android-tv;x86"
avdmanager create avd -n Shield_TV_1080p -k "system-images;android-30;android-tv;x86" -d tv_1080p
emulator -avd Shield_TV_1080p
```

The emulator's D-pad and media buttons work like the remote. To inspect the page, open
`chrome://inspect` on the PC (debug builds only).
