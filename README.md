<div align="center">

<img src="src/ytdownloader/assets/icon.png" width="112" alt="grab-yt logo">

# grab-yt

**Download videos and music. Paste a link, press Download.**

A fast, clean desktop app for Windows and Linux.

[**Download for Windows**](../../releases/latest/download/grab-yt-windows-x64-setup.exe) ·
[Linux](../../releases/latest/download/grab-yt-linux-x64.tar.gz) ·
[All versions](../../releases) ·
[Changelog](CHANGELOG.md)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img src="docs/screenshot-light.png" width="760" alt="The grab-yt window with a video ready to download and four others in the queue">
</picture>

<sub>Pictures: Blender Open Movies, CC BY</sub>

</div>

## Features

| Feature | What you get |
| --- | --- |
| **Visual** | The thumbnail, channel and duration of each video, from the link to the finished file |
| **Direct download** | No analysis step. Details are fetched while you choose a format. |
| **Video** | MP4, MKV or WebM, up to 8K when the source offers it |
| **Music** | MP3, M4A, Opus, FLAC, WAV or the original track |
| **In bulk** | Playlists, channels, search results, or several links pasted at once |
| **Clips** | Only the part you need, for example from 1:20 to 3:45 |
| **Reliable queue** | Parallel downloads that survive closing the app, then resume |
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
3. Start **grab-yt** from the Start menu.

### Linux

Requires glibc 2.39 or later: Ubuntu 24.04, Debian 13, Fedora 40 or newer.

```bash
tar xzf grab-yt-linux-x64.tar.gz && ./install.sh
```

### First launch

The app downloads its tools once: about 150 MB, then 500 MB on disk. An ffmpeg already installed on
Linux is reused.

### Updating

Close the app and install the new version over the old one. Settings and unfinished downloads are
kept, so **do not uninstall first**. *Settings* shows the version you have. The download engine,
yt-dlp, updates by itself.

## Usage

1. **Paste** a link, or type words to search YouTube.
2. **Choose** video or music, a format and a quality.
3. **Press Download.**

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

- When a resolution does not exist, the closest lower one is used.
- Files are named after the video. If the name is taken, a number is added: `Title (2).mp4`.
- A download is skipped when its file is already there.
- Video clips are saved as MP4, without chapters, subtitles or sponsor removal.

## Troubleshooting

| Message | Solution |
| --- | --- |
| YouTube is limiting your connection | Wait, or pick a browser in *Settings > Browser cookies* |
| YouTube refused the stream | *Settings > Update tools*, then try the daily builds |
| Cookies could not be read (Windows) | Use Firefox: Chrome and Edge encrypt their cookies |

**What cannot be downloaded:** DRM-protected content such as rented films, and live streams until
they have ended. Private, members-only and age-restricted videos need the cookies of an account that
can watch them.

## How it works

```mermaid
flowchart LR
    A[Link] --> B[grab-yt]
    B --> C[yt-dlp<br>finds and downloads]
    C --> D[ffmpeg<br>merges and converts]
    D --> E[Your file]
```

grab-yt is the interface and the queue. Three open-source tools do the rest:
[yt-dlp](https://github.com/yt-dlp/yt-dlp) downloads, [ffmpeg](https://ffmpeg.org) merges and
converts, and [Deno](https://deno.com) runs the scripts YouTube requires. They are
downloaded from GitHub, ffmpeg from the builds made by the yt-dlp team, and checked with SHA-256.

To build the app or change it, see the [development guide](docs/DEVELOPMENT.md).

## Responsible use

YouTube's terms of service forbid downloading outside the features it provides. Only download your
own content, freely licensed content, or content you have permission or a legal exception to copy.

grab-yt is an independent project, not affiliated with YouTube or Google.

## License

[MIT](LICENSE). yt-dlp, ffmpeg, Deno and Qt keep their own licenses.
