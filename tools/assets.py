#!/usr/bin/env python3
"""Download every image/file referenced by the archived posts so the static site
has no dependency on discourse-cdn.com (which dies with the subscription).

Writes assets/<sha1-prefix>-<basename> and data/asset_map.json (remote -> local).
"""

import glob
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "PaladinGovArchiver/1.0 (one-time archival crawl of our own forum)"
SITE = "https://gov.paladin.vote"
OUT = "assets"
# Anything hosted by us or our CDN must be localised. Third-party embeds are
# left pointing at their origin: we cannot guarantee those and rewriting them
# would misrepresent where the content came from.
OURS = re.compile(r"^https?://(gov\.paladin\.vote|[a-z0-9-]+\.discourse-cdn\.com)/", re.I)
URL_ATTR = re.compile(r'(?:src|href)="([^"]+)"')


def local_name(url):
    clean = url.split("?")[0]
    base = os.path.basename(urllib.parse.urlparse(clean).path) or "file"
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)[-60:]
    return f"{hashlib.sha1(url.encode()).hexdigest()[:10]}-{base}"


def absolutise(url):
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return SITE + url
    return url


FILE_EXT = re.compile(r"\.(png|jpe?g|gif|webp|svg|avif|ico|pdf|csv|txt|zip|mp4|webm|json)$", re.I)


def is_asset(url):
    """A real uploaded file, not a page link.

    Without this, href="/" and href="/u/<name>" get collected as "assets";
    the bare origin is then a prefix of every internal URL and corrupts them
    during rewriting.
    """
    path = urllib.parse.urlparse(url.split("?")[0]).path
    if not path or path == "/":
        return False
    if "/uploads/" in path or "/user_avatar/" in path or path.startswith("/images/"):
        return True
    return bool(FILE_EXT.search(path))


def collect():
    """Every asset URL referenced by post bodies or avatars."""
    urls = set()
    for f in glob.glob("data/topics/*.json"):
        topic = json.load(open(f))
        for p in topic["post_stream"]["posts"]:
            for raw in URL_ATTR.findall(p.get("cooked") or ""):
                u = absolutise(raw)
                if OURS.match(u) and is_asset(u):
                    urls.add(u)
            tmpl = p.get("avatar_template")
            if tmpl:
                u = absolutise(tmpl.replace("{size}", "96"))
                if is_asset(u):
                    urls.add(u)
    return sorted(urls)


def main():
    os.makedirs(OUT, exist_ok=True)
    urls = collect()
    print(f"{len(urls)} first-party assets referenced")
    mapping, failed = {}, []
    for n, url in enumerate(urls, 1):
        name = local_name(url)
        path = f"{OUT}/{name}"
        if os.path.exists(path) and os.path.getsize(path) > 0:
            mapping[url] = f"{OUT}/{name}"
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=45) as resp:
                body = resp.read()
            open(path, "wb").write(body)
            mapping[url] = f"{OUT}/{name}"
            if n % 25 == 0 or n == len(urls):
                print(f"  [{n}/{len(urls)}] {len(mapping)} ok, {len(failed)} failed")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            failed.append((url, str(e)))
        time.sleep(0.25)

    # Drop files left over from an earlier, looser definition of "asset".
    keep = {os.path.basename(v) for v in mapping.values()}
    stale = [f for f in os.listdir(OUT) if f not in keep]
    for f in stale:
        os.remove(f"{OUT}/{f}")
    if stale:
        print(f"removed {len(stale)} stale files that were not real uploads")

    json.dump(mapping, open("data/asset_map.json", "w"), indent=1)
    total = sum(os.path.getsize(f"{OUT}/{f}") for f in os.listdir(OUT))
    print(f"\n{len(mapping)} assets, {total/1e6:.1f} MB in {OUT}/")
    if failed:
        print(f"WARNING: {len(failed)} assets failed to download:")
        for url, err in failed[:15]:
            print(f"  {err}  {url}")
        json.dump(failed, open("data/asset_failures.json", "w"), indent=1)


if __name__ == "__main__":
    main()
