"""Imitates yt-dlp's output protocol; the behaviour depends on the URL."""

import json
import sys
import time
from pathlib import Path

from youtube_formats import INFO

args = sys.argv[1:]
url = sys.stdin.readline().strip() if "--batch-file" in args else args[-1]
if "--dump-single-json" in args:
    if "lookupslow" in url:
        time.sleep(0.8)
    if "@" in url:
        last = 100 if "-I" in args else 130
        entries = [{"title": f"Video {i}", "url": f"https://x.test/ok{i}"} for i in range(last)]
        print(json.dumps({"title": "Channel", "entries": entries}))
    elif "playlist" in url or "list=" in url:
        entries = [{"title": f"Title {i}", "url": f"https://x.test/ok{i}"} for i in range(1, 4)]
        print(json.dumps({"title": "My: playlist", "entries": entries}))
    elif "fail" in url:
        sys.exit("ERROR: [youtube] x: Private video. Sign in")
    elif "listing-outdated" in url:
        sys.exit("ERROR: [x] y: Oops; Confirm you are on the latest version using  yt-dlp -U")
    elif "typical" in url:
        print(json.dumps({**INFO, "webpage_url": url}))
    else:
        print(json.dumps({"title": "Clip <b>é</b>", "webpage_url": url, "duration": 61}))
    sys.exit()

reused = "--load-info-json" in args
if reused:
    url = json.loads(Path(url).read_text("utf-8"))["webpage_url"]
    if "expired" in url:
        print("ERROR: HTTP Error 403: Forbidden", flush=True)
        sys.exit(1)
folders = [args[i + 1] for i, a in enumerate(args) if a == "-P"]
home = Path(next(f for f in folders if f.startswith("home:"))[5:])
temp = Path(next(f for f in folders if f.startswith("temp:"))[5:])
for folder in (home, temp):
    folder.mkdir(parents=True, exist_ok=True)
(temp / "track.part").write_text("x")
tracks = '[{"format_id":"1","filesize":75},{"format_id":"2","filesize":25}]'
print(f'@@I ["1+2",{tracks},"Real title"]', flush=True)
print('@@P ["1",50,100,NA,1000,3]', flush=True)
print("reused lookup" if reused else "own extraction", flush=True)
if "fail" in url:
    print("ERROR: [youtube] x: Private video. Sign in", flush=True)
    sys.exit(1)
if "outdated" in url and ("forever" in url or not (temp / "tried").exists()):
    (temp / "tried").write_text("")
    print("ERROR: unable to download video data: HTTP Error 403: Forbidden", flush=True)
    sys.exit(1)
if "refused" in url and "youtube:formats=dashy" in args:
    print("[download] Got error: HTTP Error 403: Forbidden. Giving up after 10 retries", flush=True)
    sys.exit(1)
if "slow" in url and "lookupslow" not in url:
    time.sleep(60)
if "same" in url:
    url = "https://x.test/same"  # two different videos with one title
time.sleep(0.2)
target = home / f"{url.rsplit('/', 1)[-1].rsplit('=', 1)[-1]}.mp4"
target.write_text("video")
print(f"@@F [{json.dumps(str(target))}]", flush=True)
