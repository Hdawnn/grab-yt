# Development guide

Python 3.11 or later, on Windows or Linux.

## Run from source

```bash
pip install -e .[dev]
ytdownloader
```

## Check a change

```bash
pytest -n auto        # fast tests, offline
pytest -m network     # end-to-end chain with the real tools
ruff check . && ruff format .
```

GitHub Actions runs the same checks on Windows and Ubuntu for every push to `main`.

## Structure

| Folder | Role |
| --- | --- |
| `src/ytdownloader/core` | Logic without Qt: links, options, progress, errors, tools, settings, saved queue |
| `src/ytdownloader/ui` | Qt interface, processes and download queue |
| `packaging` | PyInstaller, Windows installer, Linux install script, icons |
| `tests` | Tests, with a fake yt-dlp for the offline ones |

## Design choices

- **One process per download.** The interface stays responsive, cancelling also stops ffmpeg, and one
  failure does not affect the others.
- **Tools installed apart from the app.** Sites change often: yt-dlp can be updated without a new
  version of the app.
- **Files fetched in pieces.** yt-dlp's `formats=dashy` option splits YouTube files, which arrive over
  several connections. `core/parts.py` only lets an interrupted download go on this way from a sound
  file, and a refused piece brings back a single connection.
- **An engine in waiting.** One yt-dlp process is started in advance and reads the next link from its
  standard input, which saves its start-up time.
- **Files finished aside, then moved.** An unfinished file never appears in the destination folder,
  and an existing one is never replaced.
- **Sizes predicted, not asked.** `core/formats.py` applies yt-dlp's ranking to the tracks of a video.
  The network tests compare its answers with the real choice of yt-dlp.
- **Updates.** The app reads `latest.json` from the latest release, checks the SHA-256 of the file it
  downloads, then closes while the installer replaces it.
- **Internal name.** The package, executable and settings folder are called `ytdownloader`. Renaming
  them would lose the settings of installed versions. The release files keep the name `grab-yt`, which
  installed versions look for when they update.

## Change the icon

Edit `packaging/icon.svg`, then:

```bash
pip install pillow && python packaging/make_icons.py
```

## Publish a version

1. Change `__version__` in `src/ytdownloader/__init__.py` and describe the version in
   `CHANGELOG.md`.
2. Push to `main` and wait for the checks to pass.
3. Create a release on GitHub with the tag `vX.Y.Z`, the same version as in the code. GitHub Actions
   builds the files, tests the Windows upgrade, and adds them to the release. `latest.json` comes
   last: installed apps offer the update from that moment.
