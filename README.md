# GRAB-ytb

Desktop app for Windows and Linux that downloads videos and music from YouTube, YouTube Music and
the other sites supported by [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Features

- **Paste, then Download**: no analysis step. Video details are fetched in the background as soon
  as a link is pasted, and the download reuses them.
- **Video**: MP4, MKV or WebM, up to 8K when the source offers it.
- **Audio**: MP3 (128 to 320 kbps), M4A, Opus, FLAC, WAV or the original track.
- **Playlists, channels and search**, with a list to pick from.
- Parallel downloads that can be cancelled, then resumed where they stopped.
- Metadata, thumbnail, chapters, subtitles and sponsored-segment removal.
- yt-dlp updates itself, without reinstalling the app.

## Installation

Get the files from the **Releases** page of this repository.

**Windows 10/11**: run `ytdownloader-windows-x64-setup.exe`. The file is not signed, so SmartScreen
shows a warning: choose *More info > Run anyway*.

**Linux x64** (glibc 2.39 or later: Ubuntu 24.04, Debian 13, Fedora 40…):

```bash
tar xzf ytdownloader-linux-x64.tar.gz && ./install.sh
```

**From source** (Python 3.11 or later, Linux ARM64 included):

```bash
pip install . && ytdownloader
```

On first launch, the app downloads yt-dlp, ffmpeg and deno: about 150 MB, then 500 MB on disk. An
ffmpeg already installed on the system is reused.

**Updating the app**: close it, then run the new installer over the old version. Settings and tools
are kept. The app itself does not update automatically; only yt-dlp does.

## Choosing a format

YouTube only serves compressed audio, as AAC or Opus. Converting it to FLAC, WAV or 320 kbps MP3
makes a larger file without restoring any detail.

| Goal | Choice |
| --- | --- |
| Play a video anywhere | MP4, 1080p or lower |
| Keep the best picture | MKV, best available |
| Listen anywhere | MP3 |
| Keep the best sound | Original |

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
| `src/ytdownloader/core` | Qt-free logic: queries, options, progress, errors, tools, settings |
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
