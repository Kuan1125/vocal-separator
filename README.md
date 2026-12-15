# Vocal / Instrumental Separator (人聲／伴奏分離工具)

Splits a song or video into vocals and instrumental. Everything runs locally; no API keys.
繁體中文版：[README.zh-TW.md](README.zh-TW.md) (both files are kept in sync)

![](docs/screenshot-import-en.png)
![](docs/screenshot-result-en.png)

## Requirements

- **Windows 10 / 11** (64-bit). Windows only for now.
- **Python 3.10–3.12** (3.12 recommended; install it from [python.org](https://www.python.org/downloads/) and tick "Add python.exe to PATH").
- **NVIDIA GPU** (recommended): separation is fast with one; without it the CPU is used and a song takes several minutes.
- About **6 GB** of disk space (PyTorch, models, ffmpeg); the first install downloads about 3–4 GB.

## Install

1. Get this project (green "Code" button → "Download ZIP" and unzip it, or `git clone`) into any folder.
2. Double-click **`install.bat`**. It:
   - creates `venv\` (a separate Python environment; your system Python is not touched)
   - installs PyTorch (the CUDA build with an NVIDIA GPU, otherwise the CPU build) and the other packages
   - downloads the separation models into `models\` and ffmpeg into `bin\` (sources in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md))
   - creates **人聲伴奏分離** shortcuts on the Desktop, in the Start Menu and in the app folder
3. If the connection drops, just run `install.bat` again; finished steps are skipped.

## How to open

- Double-click the **人聲伴奏分離** shortcut on the Desktop or in the Start Menu, or **`start.bat`** in the app folder.
  It is a native Windows app (`native_app.py`, PySide6): no web server, no URL, no network port; separation runs inside the app.
  The window appears in 1–2 s; a model is loaded the first time it is used and then kept, so the next song starts at once.
  Closing the window ends everything — no background processes are left. Clicking the shortcut while it is already open brings the existing window to the front instead of starting a second copy.
- Shortcuts missing? In the app folder's `tools`, right-click `make_shortcuts.ps1` → "Run with PowerShell" to recreate them.

## Language (中文 / English)

Click **中文** or **English** at the top right of the window. The whole interface (buttons, options, messages, errors, window title) switches at once; results, players and the selection stay as they are.
The choice is saved in `settings.json` and used next time. Until you pick one, the app follows the Windows display language (Chinese → 中文, English → English, anything else → 中文).
The texts live in `i18n\zh-TW.json` and `i18n\en.json`.

## Colour theme

The "Theme" menu at the top right has three themes: **Clean violet** (default), **Dark studio** and **Sakura**. The change is instant (the waveform follows), and the choice is saved in `settings.json`.

## How the screens work

The app has three screens. "**Recent songs**" is always on the left, and a status bar runs along the bottom.

1. **Import**: "Which song do you want to separate?"
   - **Paste a YouTube link** in the box at the top, or **open a file / drag one onto the window** below it (mp3 / m4a / wav / flac / mp4 / mkv …). Only one source is used at a time: pasting a link drops the chosen file, and choosing a file clears the link.
   - Pick one of the three big "What do you want" buttons: instrumental only / vocals only / both.
   - Everything else is folded under "**▸ Advanced**" (separation model, extra MP3 / FLAC, vocal de-echo / denoise, download only part of a YouTube video, download only, update the downloader).
   - Click the big "**▶ Start separating**" button (or press Enter in the link box).
2. **Working**: the song name, a big progress bar (download → convert → separate → save) and "✖ Cancel". You can do something else meanwhile; the results page opens by itself when it is done. Cancel or an error takes you back to Import.
3. **Results**: "**Listen & mix**" at the top, and two tabs below it, "**✂ Cut clips**" and "**💾 Export**". "＋ Next song" at the top right goes back to Import.

When a song has just been processed, the Import screen shows "Back to the last result →" at the bottom right.

### Listen & mix

One play button plays **Original / Instrumental / Vocals together** on one shared timeline (Space also plays / pauses):

- Each track has **M** (mute), **S** (solo — hear only this track; several can be soloed) and a volume slider.
- Click any track's small waveform to jump all tracks there.
- The original starts muted; click its M to compare it with the separated result.
- A track that was not separated this time is greyed out. The original's temporary copy is deleted after 24 h; then the app uses the source file instead (the downloaded YouTube audio or the file you chose). If neither exists, the original can't be played; the separated tracks are not affected.

### Recent songs

Every separated song is added to the top of the list on the left (up to 30, kept in `history.json`). Click one to go back to its results page — listen again or cut more clips without separating again.
If a song's files were moved or deleted, the app says so and removes it from the list (only the list entry; no files are deleted).

### Log

Click "▸ Log" at the left of the status bar to open the log above it; click again to fold it. It opens by itself when something goes wrong.

## Using a YouTube link

Accepted: `youtube.com/watch?v=…`, `youtu.be/…`, Shorts, `music.youtube.com`, mobile links. If the link carries a playlist, only that one video is downloaded.
Under "Advanced" you can download only a time range ("From" / "To", e.g. 1:20 to 2:05), download without separating (the downloaded file becomes the chosen file; click Start later), and update the downloader.

Error messages state the reason: members-only, age-restricted, private, region-blocked, live now, removed, or no network — those videos cannot be downloaded.

## The three modes

| Mode | Result |
|---|---|
| Instrumental only (remove vocals) (default) | No-vocal / karaoke version |
| Vocals only (remove background) | Clean vocals |
| Both | Both files saved |

## Models

- **BS-Roformer** (default, recommended): best quality; fast with an NVIDIA GPU.
- **HP2**: faster; removes all vocals including backing vocals.
- **HP5**: faster; removes only the lead vocal, keeps backing vocals in the instrumental.

Vocal options (vocals only): de-echo / de-reverb (DeEchoDeReverb), extra denoise (light / medium / strong).
Extra formats: MP3 (320k) / FLAC; wav is always saved.

## Cutting clips

On the results page, open the "**✂ Cut clips**" tab, pick the track, **drag** on the waveform to select a range (click = play from there, mouse wheel = zoom, double-click = show all),
"▶ Preview selection" to listen (it plays in the "Clip player" under the waveform; the clip player and Listen & mix never play at the same time), and **💾 Save selection** to save it as wav (24-bit, original sample rate and channels, 10 ms fade in/out against clicks).

### Segment list

To cut many pieces at once, collect them in the **Segment list**:

- **➕ Add to list** adds the current waveform selection. Segments show on the waveform as numbered orange bands.
- **Click a row** = highlight it on the waveform (and select it) and play it on the chosen track.
- **Double-click** Start / End / File name to edit them in place (times as `1:23.45` or `83.45`; a bad time is put back).
- **🗑 Delete selected** (or the Delete key; several rows can be selected), **Clear list**.
- **Cut from**: vocals, instrumental, or both (one file of each).
- **💾 Save all** writes every segment to `output\<song>\segments\` as `<song>_001.wav`, `<song>_002.wav`… (the number is the row), or as the File name you typed.
  With "both" the stem is added (`<song>_001_vocals.wav`, `<song>_001_instrumental.wav`). Same format as above (24-bit, original rate and channels, 10 ms fades).
  If files with those names already exist, the app asks before overwriting.
- The list stays when the same song is separated again; a different song starts with an empty list.

### Auto-split by silence

The **Auto-split by silence** panel (right of the list) finds the sounding parts of the track chosen under "Track to cut" (the vocal track works best) and fills the list, so you can check and edit it before saving. It runs in the background with progress; the window stays usable and Cancel works.

| Setting | Default | Meaning |
|---|---|---|
| Silence threshold | −40 dB | Quieter than this, relative to the loudest part, counts as silence. Lower (e.g. −50) = cuts less. |
| Min. silence | 0.40 s | Only a silence at least this long cuts; shorter pauses (breaths) stay inside a segment. |
| Min. segment | 1.0 s | Shorter segments are dropped (coughs, clicks). |
| Max. segment | 15 s | Longer segments are cut again at their quietest point. 0 = no limit. |
| Padding | 150 ms | Silence kept before/after each segment; never past the middle of the gap to the next one. |
| Result | Replace the list | Or "Add to the end of the list". |

The numbers below are folded under "▸ Split settings". "Defaults" puts them back. If nothing is found, try a lower threshold (−50 dB) or a shorter minimum segment.

## Where the output goes

The "**💾 Export**" tab on the results page lists the song's files and has three buttons: "Open folder" (the separated tracks), "Clips folder" (single saved clips) and "Segments folder" (files from the segment list's "Save all").


All paths are inside the app folder:

- `output\<song>\<song>_instrumental.wav`, `<song>_vocals.wav` (24-bit, stereo, original sample rate)
- Raw YouTube audio: `downloads\`
- Saved clips: `output\<song>\clips\`; segment list: `output\<song>\segments\`
- Recent songs list: `history.json`
- Temp files: `work\` (auto-deleted after 24 h); logs: `logs\native.log`

## Limitations

- One song at a time; long songs are slow without a GPU (CPU mode).
- Single YouTube videos only; no playlists or channels. Members-only, age-restricted, private, region-blocked and live videos cannot be downloaded.
- YouTube changes often — if downloads fail, update the downloader first (below).
- Separation is never 100% clean; a little vocal may remain in the instrumental (and vice versa).
- Clips and segments keep the original sample rate and channels (no resampling / mono / normalize).
- Windows only for now.
- Personal use only; respect copyright and YouTube's terms.

## Updating the downloader (yt-dlp)

- In the app: "🔄 Update downloader"; reopen the app afterwards to use the new version.
- Or open PowerShell in the app folder:
  `venv\Scripts\python.exe -m pip install -U yt-dlp yt-dlp-ejs deno`
  (deno is the JavaScript runtime YouTube extraction needs; it lives in this folder's venv.)

## Folder contents

`native_app.py` (app UI), `core.py` (separation / YouTube / clip core), `i18n.py` + `i18n\` (Chinese / English texts), `winutil.py` (Windows helpers),
`install.bat` (install), `start.bat` (open), `requirements.txt` (packages), `app.ico` (icon), `engine\` (UVR5 / BS-Roformer separation code),
`tools\` (model download, shortcut and icon scripts), `test\` (tests: `make_test_audio.py` writes a synthetic song, `run_test.py` runs every mode).

Created by the install (not in the repository): `venv\`, `models\`, `bin\` (ffmpeg). Created while using the app: `settings.json` (language and theme), `history.json` (recent songs), `output\`, `downloads\`, `work\`, `logs\`.

## License

The code of this project is under the [MIT license](LICENSE). The separation code in `engine\`, the models and ffmpeg come from other open-source projects; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for sources and licenses.
The YouTube download feature is for personal use only; respect YouTube's terms and copyright.
