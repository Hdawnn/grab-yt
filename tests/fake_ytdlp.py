"""Imite le protocole de sortie de yt-dlp ; le comportement dépend de l'URL."""

import json
import sys
import time
from pathlib import Path

args = sys.argv[1:]
url = args[-1]
if "--dump-single-json" in args:
    if "playlist" in url:
        entries = [{"title": f"Titre {i}", "url": f"https://x.test/ok{i}"} for i in range(1, 4)]
        print(json.dumps({"title": "Ma: playlist", "entries": entries}))
    elif "fail" in url:
        sys.exit("ERROR: [youtube] x: Private video. Sign in")
    else:
        formats = [{"width": 1920, "height": 1080, "vcodec": "h264"}]
        print(json.dumps({"title": "Clip <b>é</b>", "webpage_url": url, "formats": formats}))
    sys.exit()

folders = [args[i + 1] for i, a in enumerate(args) if a == "-P"]
home = Path(next(f for f in folders if f.startswith("home:"))[5:])
temp = Path(next(f for f in folders if f.startswith("temp:"))[5:])
temp.mkdir(parents=True, exist_ok=True)
(temp / "piste.part").write_text("x")
print('@@I ["1+2",[{"format_id":"1","filesize":75},{"format_id":"2","filesize":25}]]', flush=True)
print('@@P ["1",50,100,NA,1000,3]', flush=True)
if "fail" in url:
    print("ERROR: [youtube] x: Private video. Sign in", flush=True)
    sys.exit(1)
if "slow" in url:
    time.sleep(60)
time.sleep(0.2)
target = home / f"{url.rsplit('/', 1)[-1]}.mp4"
target.write_text("video")
print(f"@@F [{json.dumps(str(target))}]", flush=True)
