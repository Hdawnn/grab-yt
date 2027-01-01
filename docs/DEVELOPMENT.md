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
  version of grab-yt.
- **Files finished aside, then moved.** An unfinished file never appears in the destination folder,
  and an existing one is never replaced.
- **Sizes predicted, not asked.** `core/formats.py` applies yt-dlp's ranking to the tracks of a video.
  The network tests compare its answers with the real choice of yt-dlp.
- **Updates.** The app reads `latest.json` from the latest release, checks the SHA-256 of the file it
  downloads, then closes while the installer replaces it.
- **Internal name.** The package, executable and settings folder are called `ytdownloader`. Renaming
  them would lose the settings of installed versions.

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
