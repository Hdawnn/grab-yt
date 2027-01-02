<div align="center">

<img src="src/ytdownloader/assets/icon.png" width="112" alt="Grab logo">

# Grab-YT

**Download videos and music. Paste a link, press Download.**

A fast, clean desktop app for Windows and Linux.

[![Current version](https://img.shields.io/github/v/release/Hdawnn/grab-yt?style=for-the-badge&label=version&labelColor=24292f&color=57606a)](../../releases/latest)

[**Download for Windows**](../../releases/latest/download/grab-yt-windows-x64-setup.exe) ·
[Linux](../../releases/latest/download/grab-yt-linux-x64.tar.gz) ·
[All versions](../../releases) ·
[Changelog](CHANGELOG.md)

<br>

<img src="docs/screenshot.png" width="760" alt="The Grab window with a video ready to download and four others in the queue">

</div>

## Features

| Feature | What you get |
| --- | --- |
| **Visual** | The thumbnail, channel and duration of each video, from the link to the finished file |
| **Your color** | Dark by default, or any color you pick with the mouse |
| **Direct download** | Copy a link, open the app: the video is there. No analysis step. |
| **Fast** | Title and picture at once, while the download engine is already at work |
| **Video** | MP4, MKV or WebM, up to 8K, with the size of the file before you download |
| **Music** | MP3, M4A, Opus, FLAC, WAV or the original track |
| **In bulk** | Playlists, channels, search results, or several links pasted at once |
| **Clips** | Only the part you need, for example from 1:20 to 3:45 |
| **Reliable queue** | Parallel downloads that survive closing the app, then resume |
| **Always up to date** | New versions install in one click, and the engine repairs itself |
| **Extras** | Thumbnail, metadata, chapters, subtitles, sponsored-segment removal |

It works with YouTube, YouTube Music and the
[other sites supported by yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md).

## Installation

| System | File |
| --- | --- |
| **Windows 10/11** | [Installer](../../releases/latest/download/grab-yt-windows-x64-setup.exe) (recommended) |
| Windows 10/11 | [Portable ZIP](../../releases/latest/download/grab-yt-windows-x64-portable.zip), nothing to install |
| Linux x64 | [Archive](../../releases/latest/download/grab-yt-linux-x64.tar.gz) |

### Windows

1. Open the downloaded installer. No administrator rights are needed.
2. If SmartScreen shows a warning, choose *More info > Run anyway*: the file is not signed.
3. Start **Grab** from the Start menu.

### Linux

Requires glibc 2.39 or later: Ubuntu 24.04, Debian 13, Fedora 40 or newer.

```bash
tar xzf grab-yt-linux-x64.tar.gz && ./install.sh
```

### First launch

The app downloads its tools once: about 160 MB, then 330 MB on disk on Windows and
540 MB on Linux. An ffmpeg already installed on Linux is reused.

### Updating

When a new version exists, an **Update** button appears next to *Settings*. It downloads the version,
installs it and opens the app again. Settings and unfinished downloads are kept.

- **Before 1.7.0**, the app was called grab-yt. The update renames it, and the shortcuts with it.
- **Before 1.5.0**, there is no such button: close the app and install the new version over the old
  one. Do not uninstall first.
- **Portable ZIP**: the button opens the download page.
- The download engine, yt-dlp, updates by itself.

## Usage

1. **Copy** a YouTube link and open Grab, paste any other link, or type words to search YouTube.
2. **Choose** video or music, a format and a quality.
3. **Press Download.**

### Changing the color

Open *Settings*, press the **Color** button and move the handle: the window follows at once. Texts
adapt to stay readable on any color. *Back to dark* restores the original look.

<img src="docs/colors.png" width="440" alt="The color picker: a square of shades above a bar of hues">

### Which format?

| Goal | Choice |
| --- | --- |
| Play a video anywhere | MP4, 1080p or lower |
| Keep the best picture | MKV, best available |
| Listen anywhere | MP3 |
| Keep the best sound | Original |

YouTube only serves compressed audio. Converting it to FLAC, WAV or 320 kbps MP3 makes a larger file
without restoring any detail.

### Good to know

- *Settings* can download YouTube files in several pieces at once. This is experimental: it may be
  faster, or refused by YouTube. It needs *Speed limit* to stay on *Unlimited*.
- When a resolution does not exist, the closest lower one is used. Sizes are estimates.
- Only YouTube links are picked up from the clipboard, and nothing else in it is used. This can be
  turned off in *Settings*.
- Files are named after the video. If the name is taken, a number is added: `Title (2).mp4`.
- A download is skipped when its file is already there.
- Video clips are saved as MP4, without chapters, subtitles or sponsor removal.

## Troubleshooting

| Message | Solution |
| --- | --- |
| YouTube is limiting your connection | Wait, or pick a browser in *Settings > Browser cookies* |
| The site refused this download | Turn on the daily yt-dlp builds in *Settings*, then try again |
| Cookies could not be read (Windows) | Use Firefox: Chrome and Edge encrypt their cookies |

**What cannot be downloaded:** DRM-protected content such as rented films, and live streams until
they have ended. Private, members-only and age-restricted videos need the cookies of an account that
can watch them.

## Responsible use

YouTube's terms of service forbid downloading outside the features it provides. Only download your
own content, freely licensed content, or content you have permission or a legal exception to copy.

Grab is an independent project, not affiliated with YouTube or Google.

## Contributing

The [development guide](docs/DEVELOPMENT.md) explains how to run, test and build the app.

## License

[MIT](LICENSE). yt-dlp, ffmpeg, Deno, Qt and the Inter typeface keep their own licenses.
