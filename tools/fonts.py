#!/usr/bin/env python3
"""Vendor the three open-source fonts into static/ so the archive makes no
external requests. Hotlinking Google Fonts would also mean every reader's IP
goes to Google, which is a GDPR problem for an EU DAO's public record.

Fraunces, Newsreader and IBM Plex Mono are all SIL Open Font License 1.1,
which permits redistribution. See static/fonts/OFL.txt.
"""

import hashlib
import os
import re
import urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
SPECS = [
    ("Fraunces", "Fraunces:opsz,wght,SOFT,WONK@9..144,400..700,0..100,0..1"),
    ("Newsreader", "Newsreader:ital,opsz,wght@0,6..72,400..600;1,6..72,400"),
    ("IBMPlexMono", "IBM+Plex+Mono:wght@400;500"),
]
OUT = "static"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=45).read()


def main():
    os.makedirs(f"{OUT}/fonts", exist_ok=True)
    css, kept = [], 0
    for name, spec in SPECS:
        sheet = fetch(f"https://fonts.googleapis.com/css2?family={spec}&display=swap").decode()
        blocks = re.findall(r"/\*\s*([\w\-\[\]]+)\s*\*/\s*(@font-face\s*\{[^}]*\})", sheet)
        for subset, block in blocks:
            # English-language forum: the cyrillic/greek/vietnamese subsets
            # would triple the payload for no reader.
            if not subset.startswith("latin"):
                continue
            m = re.search(r"url\((https://[^)]+\.woff2)\)", block)
            if not m:
                continue
            url = m.group(1)
            fn = f"{name}-{subset}-{hashlib.sha1(url.encode()).hexdigest()[:8]}.woff2"
            open(f"{OUT}/fonts/{fn}", "wb").write(fetch(url))
            css.append(f"/* {name} {subset} */\n" + block.replace(url, f"fonts/{fn}"))
            kept += 1
    open(f"{OUT}/fonts.css", "w").write("\n".join(css) + "\n")
    size = sum(os.path.getsize(f"{OUT}/fonts/{f}") for f in os.listdir(f"{OUT}/fonts")
               if f.endswith(".woff2"))
    print(f"{kept} @font-face rules, {size/1024:.0f} KB in {OUT}/fonts/")


if __name__ == "__main__":
    main()
