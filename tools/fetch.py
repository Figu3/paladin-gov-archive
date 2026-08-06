#!/usr/bin/env python3
"""Fetch every public topic, post, category and user from a Discourse instance
into a local JSON dump. Read-only: issues GETs only.

Usage: python3 tools/fetch.py [--site https://gov.paladin.vote] [--out data]
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

UA = "PaladinGovArchiver/1.0 (one-time archival crawl of our own forum)"
DELAY = 0.4
MAX_RETRY = 5


def get(url, expect_json=True):
    """GET with retry/backoff on 429 and 5xx. Returns parsed JSON or bytes."""
    for attempt in range(MAX_RETRY):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
            time.sleep(DELAY)
            return json.loads(raw) if expect_json else raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504):
                wait = min(60, 2 ** attempt * 3)
                print(f"  {e.code} on {url}, backing off {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            wait = min(30, 2 ** attempt * 2)
            print(f"  {e} on {url}, retry in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"giving up on {url}")


def sitemap_topic_ids(site):
    """Topic ids advertised in the sitemap, used as a coverage cross-check."""
    ids = set()
    index = get(f"{site}/sitemap.xml", expect_json=False)
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    for sm in ET.fromstring(index).iter(f"{ns}loc"):
        body = get(sm.text, expect_json=False)
        for loc in ET.fromstring(body).iter(f"{ns}loc"):
            m = re.search(r"/t/[^/]+/(\d+)", loc.text or "")
            if m:
                ids.add(int(m.group(1)))
    return ids


def all_topics(site):
    """Every topic reachable from /latest, walking Discourse's pagination."""
    topics, page = {}, 0
    while True:
        data = get(f"{site}/latest.json?page={page}&order=created")
        batch = (data or {}).get("topic_list", {}).get("topics", [])
        if not batch:
            break
        for t in batch:
            topics[t["id"]] = t
        print(f"  /latest page {page}: {len(batch)} topics (total {len(topics)})")
        page += 1
        if page > 100:
            break
    return topics


def full_topic(site, tid):
    """A topic with its complete post stream, not just the first page."""
    topic = get(f"{site}/t/{tid}.json?track_visit=false&forceLoad=true")
    if topic is None:
        return None
    stream = topic.get("post_stream", {})
    have = {p["id"] for p in stream.get("posts", [])}
    missing = [pid for pid in stream.get("stream", []) if pid not in have]
    for i in range(0, len(missing), 100):
        chunk = missing[i:i + 100]
        qs = "&".join(f"post_ids[]={pid}" for pid in chunk)
        more = get(f"{site}/t/{tid}/posts.json?{qs}")
        stream["posts"].extend((more or {}).get("post_stream", {}).get("posts", []))
    stream["posts"].sort(key=lambda p: p.get("post_number", 0))
    return topic


def complete_categories(site, categories, topic_ids):
    """/categories.json omits archived and sub-categories, but topics still
    reference them. Fetch each missing one so no topic ends up orphaned."""
    listing = categories["category_list"]["categories"]
    known = {c["id"] for c in listing}
    used = set()
    for tid in topic_ids:
        try:
            t = json.load(open(f"data/topics/{tid}.json"))
        except FileNotFoundError:
            continue
        if t.get("category_id"):
            used.add(t["category_id"])
    added = 0
    for cid in sorted(used - known):
        show = get(f"{site}/c/{cid}/show.json")
        cat = (show or {}).get("category")
        if cat:
            listing.append(cat)
            added += 1
            print(f"  recovered category {cid}: {cat.get('name')}")
        else:
            listing.append({"id": cid, "name": "Archived category",
                            "slug": f"category-{cid}", "description": ""})
            print(f"  category {cid} not public, using placeholder")
            added += 1
    print(f"  {added} categories added, {len(listing)} total")
    return categories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="https://gov.paladin.vote")
    ap.add_argument("--out", default="data")
    args = ap.parse_args()
    site = args.site.rstrip("/")
    out = args.out
    os.makedirs(f"{out}/topics", exist_ok=True)

    print("== site metadata ==")
    about = get(f"{site}/about.json")
    categories = get(f"{site}/categories.json")
    json.dump(about, open(f"{out}/about.json", "w"), indent=1)
    json.dump(categories, open(f"{out}/categories.json", "w"), indent=1)

    print("== enumerating topics ==")
    topics = all_topics(site)
    sm_ids = sitemap_topic_ids(site)
    only_sitemap = sm_ids - set(topics)
    if only_sitemap:
        print(f"  sitemap has {len(only_sitemap)} topics /latest missed, adding them")
        for tid in only_sitemap:
            topics[tid] = {"id": tid}

    print(f"== fetching {len(topics)} topics ==")
    manifest, posts_seen, failed = [], 0, []
    for n, tid in enumerate(sorted(topics), 1):
        topic = full_topic(site, tid)
        if topic is None:
            failed.append(tid)
            print(f"  [{n}/{len(topics)}] {tid}: GONE (404)")
            continue
        json.dump(topic, open(f"{out}/topics/{tid}.json", "w"), indent=1)
        got = len(topic["post_stream"]["posts"])
        want = len(topic["post_stream"].get("stream", [])) or got
        posts_seen += got
        flag = "" if got == want else f"  !! {got}/{want} posts"
        print(f"  [{n}/{len(topics)}] {tid} {topic.get('slug','')[:44]} {got}p{flag}")
        manifest.append({
            "id": tid,
            "slug": topic.get("slug"),
            "title": topic.get("title"),
            "category_id": topic.get("category_id"),
            "created_at": topic.get("created_at"),
            "posts": got,
            "expected_posts": want,
        })

    print("== completing category metadata ==")
    categories = complete_categories(site, categories, sorted(topics))
    json.dump(categories, open(f"{out}/categories.json", "w"), indent=1)

    json.dump({
        "site": site,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "topic_count": len(manifest),
        "post_count": posts_seen,
        "sitemap_topic_count": len(sm_ids),
        "failed_topic_ids": failed,
        "topics": manifest,
    }, open(f"{out}/manifest.json", "w"), indent=1)

    print(f"\n{len(manifest)} topics, {posts_seen} posts written to {out}/")
    if failed:
        print(f"WARNING: {len(failed)} topics 404'd: {failed}")
    short = [t for t in manifest if t["posts"] != t["expected_posts"]]
    if short:
        print(f"WARNING: {len(short)} topics have incomplete post streams")


if __name__ == "__main__":
    main()
