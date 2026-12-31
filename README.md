# GRAB-ytb

Desktop app for Windows and Linux that downloads videos and music from YouTube, YouTube Music and
the other sites supported by [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Download

| System | File |
| --- | --- |
| **Windows 10/11** | **[Download the installer](https://github.com/Hdawnn/GRAB-ytb/releases/latest/download/ytdownloader-windows-x64-setup.exe)** |
| Windows, without installing | [Portable ZIP](https://github.com/Hdawnn/GRAB-ytb/releases/latest/download/ytdownloader-windows-x64-portable.zip) |
| Linux x64 | [tar.gz archive](https://github.com/Hdawnn/GRAB-ytb/releases/latest/download/ytdownloader-linux-x64.tar.gz) |

These links always point to the [latest release](https://github.com/Hdawnn/GRAB-ytb/releases/latest). The repository is private, so sign in to
GitHub first; otherwise the links show a 404 page.

### Install on Windows

1. Download the installer above and open it from your *Downloads* folder.
2. If SmartScreen shows a warning, choose *More info > Run anyway*: the file is not signed.
3. Follow the steps, then start **GRAB-ytb** from the Start menu.
4. On first launch, wait for the tools to download (about 150 MB, then 500 MB on disk).

### Update to a new version

The app does not update itself. Close it, download the installer again and run it: it replaces the
old version and keeps your settings. **Do not uninstall first.** The version you have is shown at
the bottom of *Settings*. Only yt-dlp, the download engine, updates automatically.

### Install on Linux

Requires glibc 2.39 or later (Ubuntu 24.04, Debian 13, Fedora 40…). Run the same command to update.

```bash
tar xzf ytdownloader-linux-x64.tar.gz && ./install.sh
```

An ffmpeg already installed on the system is reused.

### Run from source

Python 3.11 or later, Linux ARM64 included.

```bash
pip install . && ytdownloader
```

## Features

- **Paste, then Download**: no analysis step. Video details are fetched in the background as soon
  as a link is pasted, and the download reuses them.
- **Video**: MP4, MKV or WebM, up to 8K when the source offers it.
- **Audio**: MP3 (128 to 320 kbps), M4A, Opus, FLAC, WAV or the original track.
- **Playlists, channels and search**, with a list to pick from.
- **Several links at once**: paste them all, separated by spaces or new lines.
- **Clips**: download only a part of a video, for example from 1:20 to 3:45.
- Parallel downloads that can be cancelled, then resumed where they stopped. The queue survives
  closing the app and continues when it opens again.
- A notification when everything is finished and you are in another window.
- Metadata, thumbnail, chapters, subtitles and sponsored-segment removal.
- yt-dlp updates itself, without reinstalling the app.

## Choosing a format

YouTube only serves compressed audio, as AAC or Opus. Converting it to FLAC, WAV or 320 kbps MP3
makes a larger file without restoring any detail.

| Goal | Choice |
| --- | --- |
| Play a video anywhere | MP4, 1080p or lower |
| Keep the best picture | MKV, best available |
| Listen anywhere | MP3 |
| Keep the best sound | Original |

Files are named after the video. When the name is taken, a number is added: `Title (2).mp4`. An
option in *Settings* adds the resolution and video ID. Repeating a download whose file is still
there does nothing.

Video clips are saved as MP4, the only format that can be cut at the exact time without
re-encoding. They leave out chapters, subtitles and sponsor removal, which follow the timing of the
whole video.

If a video does not exist in the chosen resolution, the closest lower one is used.

## Troubleshooting

| Message | Solution |
| --- | --- |
| YouTube is limiting your connection | Wait, or pick a browser in *Settings > Browser cookies* |
| YouTube refused the stream | *Settings > Update tools*, then try the daily builds |
| Cookies could not be read (Windows) | Use Firefox: Chrome and Edge encrypt their cookies |

DRM-protected content (rented or purchased films) cannot be downloaded, a live stream can only be
downloaded once it has ended, and private or paid videos require an account with access to them.

## Development

```bash
pip install -e .[dev]
pytest -n auto        # fast tests, offline
pytest -m network     # end-to-end chain with the real tools
ruff check . && ruff format .
```

| Folder | Role |
| --- | --- |
| `src/ytdownloader/core` | Qt-free logic: queries, options, progress, errors, tools, settings, saved queue |
| `src/ytdownloader/ui` | Qt interface, processes and download queue |
| `packaging` | PyInstaller, Windows installer, Linux install script |

Each download runs in its own yt-dlp process: the interface stays responsive, cancelling also stops
ffmpeg, and one failure does not affect the others. The tools come from their official GitHub
releases and are checked with SHA-256.

To publish a version, change `__version__` in `src/ytdownloader/__init__.py`, then push a `vX.Y.Z`
tag or create the release on GitHub. GitHub Actions adds the executables to it.

## Responsible use

YouTube's terms of service forbid downloading outside the features it provides. Only download your
own content, freely licensed content, or content you have permission or a legal exception to copy.
