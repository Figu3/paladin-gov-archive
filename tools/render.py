#!/usr/bin/env python3
"""Render the JSON dump into a self-contained static archive under site/.

URL structure mirrors Discourse exactly, so every link ever posted to Twitter,
Snapshot or a doc still resolves:
    /t/<slug>/<id>/          topic
    /t/<slug>/<id>/<n>/      permalink to post n (redirects to the anchor)
    /t/<id>/                 slugless topic link (redirects)
    /c/<slug>/<id>/          category
Paths are relative, so the archive also works from a plain folder or IPFS.
"""

import html
import json
import os
import re
import shutil
from datetime import datetime, timezone

SITE_TITLE = "Paladin Governance"
SITE_SUB = "Forum archive"
SOURCE = "gov.paladin.vote"
BASE_URL = "https://gov.paladin.vote"  # where the archive will be served
NOTICE = (
    "Paladin DAO has wound down. This is a frozen, read-only mirror of the "
    "governance forum, preserved so the public record of every proposal, vote "
    "and debate stays reachable. Nothing here can be replied to."
)

OUT = "site"
CODE_RE = re.compile(r"^\s*(PIP|PGM|PIR|PEP|PGP)[\s\-–]*(\d+|XX)\b", re.I)
SCRIPT_RE = re.compile(r"<script\b.*?</script>", re.S | re.I)
ATTR_RE = re.compile(r'\b(src|href|srcset|data-download-href)="([^"]*)"', re.I)
TOPIC_URL = re.compile(
    r'^(?:https?://gov\.paladin\.vote)?/t/([^/?#]+)/(\d+)(?:/(\d+))?/?(?:[?#].*)?$', re.I)
CATEGORY_URL = re.compile(
    r'^(?:https?://gov\.paladin\.vote)?/c/(?:[^/?#]+/)*(\d+)/?(?:[?#].*)?$', re.I)
TOPIC_SLUG_URL = re.compile(
    r'^(?:https?://gov\.paladin\.vote)?/t/([^/?#]+)/?(?:[?#].*)?$', re.I)
FIRST_PARTY = re.compile(
    r'^(?:https?:)?//(?:gov\.paladin\.vote|[a-z0-9-]+\.discourse-cdn\.com)/', re.I)
PIXEL = ("data:image/gif;base64,"
         "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
USER_HREF = re.compile(
    r'<a class="mention" href="[^"]*/u/([^"]+)"[^>]*>', re.I)


def esc(s):
    return html.escape(s or "", quote=True)


def rel(depth):
    """Prefix that walks back up to the archive root from a page `depth` deep."""
    return "../" * depth if depth else ""


def fmt_date(iso, short=False):
    if not iso:
        return ""
    d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    return d.strftime("%d %b %Y") if short else d.strftime("%d %B %Y")


def plain(cooked):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", cooked or "")).strip()


def code_of(title):
    m = CODE_RE.match(title or "")
    return f"{m.group(1).upper()}-{m.group(2).upper()}" if m else None


class Renderer:
    def __init__(self):
        self.assets = json.load(open("data/asset_map.json"))
        self.manifest = json.load(open("data/manifest.json"))
        cats = json.load(open("data/categories.json"))["category_list"]["categories"]
        self.cats = {c["id"]: c for c in cats}
        self.lookup = self.build_lookup()
        self.topics = {}
        for t in self.manifest["topics"]:
            self.topics[t["id"]] = json.load(open(f"data/topics/{t['id']}.json"))
        # Chronological spine used for prev/next and for the index ordering.
        self.order = sorted(self.topics.values(), key=lambda t: t.get("created_at") or "")
        self.by_slug = {t.get("slug"): t["id"] for t in self.topics.values() if t.get("slug")}

    # -- rewriting ---------------------------------------------------------
    def build_lookup(self):
        """remote URL -> local path, keyed by every spelling posts use.

        Rewriting is done per whole attribute value rather than by substring
        replacement: the origin itself can appear in the map, and replacing it
        as a substring would corrupt every other URL on the page.
        """
        look = {}
        for remote, local in self.assets.items():
            look[remote] = local
            if remote.startswith("https://gov.paladin.vote"):
                look[remote[len("https://gov.paladin.vote"):]] = local
            look[remote.replace("https://", "//", 1)] = local
            look[remote.replace("https://", "http://", 1)] = local
        return look

    def one_url(self, value, up):
        """Rewrite a single URL: our upload -> local copy, our topic -> archived
        page. Anything else is left exactly as posted."""
        v = html.unescape(value.strip())
        local = self.lookup.get(v) or self.lookup.get(v.split("?")[0])
        if local:
            return up + local
        if v.rstrip("/") in ("https://gov.paladin.vote", "http://gov.paladin.vote"):
            return up or "./"
        m = TOPIC_URL.match(v)
        if m:
            slug, tid, postno = m.group(1), int(m.group(2)), m.group(3)
            if tid in self.topics:
                slug = self.topics[tid].get("slug") or slug
                anchor = f"#post-{postno}" if postno else ""
                return f"{up}t/{slug}/{tid}/{anchor}"
            return None  # topic no longer public: caller neutralises the link
        m = CATEGORY_URL.match(v)
        if m:
            cid = int(m.group(1))
            cat = self.cats.get(cid)
            return f"{up}c/{cat['slug']}/{cid}/" if cat else None
        m = TOPIC_SLUG_URL.match(v)
        if m:
            tid = self.by_slug.get(m.group(1))
            return f"{up}t/{m.group(1)}/{tid}/" if tid else None
        # A first-party upload we could not download stays broken forever;
        # better an invisible pixel than a permanent request to a dead CDN.
        if FIRST_PARTY.match(v):
            return None
        return value

    def localise(self, cooked, depth):
        out = SCRIPT_RE.sub("", cooked or "")
        up = rel(depth)

        def attr(m):
            name, value, dead = m.group(1), m.group(2), False
            if name == "srcset":
                parts = []
                for item in value.split(","):
                    bits = item.strip().split(None, 1)
                    if not bits:
                        continue
                    new = self.one_url(bits[0], up)
                    parts.append(" ".join([new or bits[0]] + bits[1:]))
                return f'{name}="{", ".join(parts)}"'
            new = self.one_url(value, up)
            if new is None:
                if name.lower() == "src":
                    return f'{name}="{PIXEL}" data-missing-asset="1"'
                new, dead = "#", True
            return f'{name}="{esc(new)}"' + (' data-dead-link="1"' if dead else "")

        out = ATTR_RE.sub(attr, out)
        # No user profiles in the archive: keep @mentions as plain text.
        out = USER_HREF.sub(r'<span class="mention" title="\1">', out)
        out = re.sub(r"(<span class=\"mention\"[^>]*>[^<]*)</a>", r"\1</span>", out)
        return out

    def avatar(self, post, depth):
        tmpl = post.get("avatar_template") or ""
        url = tmpl.replace("{size}", "96")
        if url.startswith("/"):
            url = "https://gov.paladin.vote" + url
        elif url.startswith("//"):
            url = "https:" + url
        local = self.assets.get(url)
        return rel(depth) + local if local else None

    # -- page chrome -------------------------------------------------------
    def shell(self, depth, title, body, desc="", extra_head="", cls=""):
        up = rel(depth)
        return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index, follow">
<link rel="stylesheet" href="{up}fonts.css">
<link rel="stylesheet" href="{up}style.css">
{extra_head}
</head>
<body class="{cls}">
<a class="skip" href="#main">Skip to content</a>
<div class="grain" aria-hidden="true"></div>
{body}
<footer class="foot">
  <div class="foot-in">
    <p><strong>{esc(SITE_TITLE)}</strong> {esc(SITE_SUB)}. Frozen mirror of
       <span class="mono">{esc(SOURCE)}</span>, captured
       {fmt_date(self.manifest['fetched_at'])}.</p>
    <p class="dim">{self.manifest['topic_count']} topics &middot;
       {self.manifest['post_count']} posts &middot; static, no tracking, no cookies.</p>
  </div>
</footer>
</body>
</html>
"""

    def seal(self):
        year = fmt_date(self.manifest["fetched_at"])[-4:]
        return (f'<div class="seal" role="img" aria-label="Archived {year}">'
                f'<span class="seal-top">Archived</span>'
                f'<span class="seal-year">{year}</span>'
                f'<span class="seal-bot">Read only</span></div>')

    # -- pages -------------------------------------------------------------
    def topic_page(self, topic):
        tid = topic["id"]
        slug = topic.get("slug") or "topic"
        depth = 3  # t/<slug>/<id>/
        up = rel(depth)
        cat = self.cats.get(topic.get("category_id"), {})
        posts = topic["post_stream"]["posts"]
        code = code_of(topic.get("title"))

        idx = next((i for i, t in enumerate(self.order) if t["id"] == tid), 0)
        prev_t = self.order[idx - 1] if idx > 0 else None
        next_t = self.order[idx + 1] if idx < len(self.order) - 1 else None

        rows = []
        for p in posts:
            if p.get("action_code"):
                rows.append(
                    f'<li class="small-action"><span class="mono">{esc(p.get("username"))}</span> '
                    f'{esc((p.get("action_code") or "").replace("_", " "))} '
                    f'&middot; {fmt_date(p.get("created_at"), True)}</li>')
                continue
            av = self.avatar(p, depth)
            av_html = (f'<img class="av" src="{esc(av)}" alt="" width="40" height="40" loading="lazy">'
                       if av else '<span class="av av-none" aria-hidden="true"></span>')
            likes = next((a.get("count", 0) for a in (p.get("actions_summary") or [])
                          if a.get("id") == 2), 0)
            like_html = f'<span class="likes" title="{likes} likes">&hearts; {likes}</span>' if likes else ""
            name = p.get("name") or ""
            sub = f'<span class="realname">{esc(name)}</span>' if name and name != p.get("username") else ""
            rows.append(f"""<li class="post" id="post-{p.get('post_number')}">
  <div class="post-head">
    {av_html}
    <div class="who"><span class="user mono">{esc(p.get('username'))}</span>{sub}</div>
    <div class="when">
      <a class="permalink mono" href="#post-{p.get('post_number')}">#{p.get('post_number')}</a>
      <time datetime="{esc(p.get('created_at'))}">{fmt_date(p.get('created_at'), True)}</time>
      {like_html}
    </div>
  </div>
  <div class="cooked">{self.localise(p.get('cooked'), depth)}</div>
</li>""")

        nav = []
        if prev_t:
            nav.append(f'<a class="pn prev" href="{up}t/{prev_t.get("slug")}/{prev_t["id"]}/">'
                       f'<span class="pn-l">Previous</span>{esc(prev_t.get("title"))}</a>')
        if next_t:
            nav.append(f'<a class="pn next" href="{up}t/{next_t.get("slug")}/{next_t["id"]}/">'
                       f'<span class="pn-l">Next</span>{esc(next_t.get("title"))}</a>')

        body = f"""<header class="bar">
  <a class="home" href="{up}">{esc(SITE_TITLE)}</a>
  <span class="bar-tag mono">Archived &middot; read only</span>
</header>
<main id="main" class="wrap topic">
  <article>
    <div class="crumbs">
      <a href="{up}c/{esc(cat.get('slug',''))}/{cat.get('id','')}/">{esc(cat.get('name','Uncategorized'))}</a>
      {f'<span class="code mono">{esc(code)}</span>' if code else ''}
    </div>
    <h1>{esc(topic.get('title'))}</h1>
    <p class="tmeta mono">
      {fmt_date(topic.get('created_at'))} &middot;
      {len([p for p in posts if not p.get('action_code')])} posts &middot;
      {topic.get('views', 0)} views &middot;
      {topic.get('participant_count', 0)} participants
    </p>
    <ol class="posts">{''.join(rows)}</ol>
  </article>
  <nav class="prevnext">{''.join(nav)}</nav>
</main>"""
        d = f"{OUT}/t/{slug}/{tid}"
        os.makedirs(d, exist_ok=True)
        open(f"{d}/index.html", "w").write(
            self.shell(depth, f"{topic.get('title')} — {SITE_TITLE}", body,
                       plain(posts[0].get("cooked"))[:180] if posts else ""))

        # Deep links: /t/<slug>/<id>/<n>/ and the slugless /t/<id>/
        for p in posts:
            n = p.get("post_number")
            os.makedirs(f"{d}/{n}", exist_ok=True)
            open(f"{d}/{n}/index.html", "w").write(self.redirect(f"../#post-{n}"))
        os.makedirs(f"{OUT}/t/{tid}", exist_ok=True)
        open(f"{OUT}/t/{tid}/index.html", "w").write(
            self.redirect(f"../{slug}/{tid}/"))

    def redirect(self, target):
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
                f'<meta http-equiv="refresh" content="0; url={esc(target)}">'
                f'<link rel="canonical" href="{esc(target)}">'
                f'<title>Redirecting</title></head>'
                f'<body><p>Redirecting to <a href="{esc(target)}">the archived topic</a>.</p>'
                f'</body></html>')

    def topic_row(self, t, depth, show_cat=True):
        cat = self.cats.get(t.get("category_id"), {})
        code = code_of(t.get("title"))
        title = t.get("title") or ""
        if code:
            title = CODE_RE.sub("", title).lstrip(" :–-")
        n = len([p for p in t["post_stream"]["posts"] if not p.get("action_code")])
        catspan = (f'<span class="cat c{cat.get("id",0)}">{esc(cat.get("name",""))}</span>'
                   if show_cat else "")
        return f"""<li class="row" data-cat="{cat.get('id','')}" data-id="{t['id']}">
  <a href="{rel(depth)}t/{esc(t.get('slug'))}/{t['id']}/">
    <span class="row-code mono">{esc(code) if code else ''}</span>
    <span class="row-title">{esc(title)}</span>
  </a>
  <span class="row-meta mono">{catspan}<span class="n">{n} posts</span>
    <time datetime="{esc(t.get('created_at'))}">{fmt_date(t.get('created_at'), True)}</time></span>
</li>"""

    def index_page(self):
        by_year = {}
        for t in sorted(self.order, key=lambda x: x.get("created_at") or "", reverse=True):
            by_year.setdefault((t.get("created_at") or "")[:4], []).append(t)

        chips = "".join(
            f'<button class="chip" data-cat="{c["id"]}">{esc(c["name"])}</button>'
            for c in sorted(self.cats.values(), key=lambda c: -(c.get("topic_count") or 0))
            if any(t.get("category_id") == c["id"] for t in self.order))

        sections = "".join(
            f'<section class="year"><h2 class="yr"><span>{esc(y)}</span></h2>'
            f'<ol class="rows">{"".join(self.topic_row(t, 0) for t in ts)}</ol></section>'
            for y, ts in sorted(by_year.items(), reverse=True))

        span = (f"{(self.order[0].get('created_at') or '')[:4]}–"
                f"{(self.order[-1].get('created_at') or '')[:4]}")
        stats = json.load(open("data/about.json"))["about"]["stats"]

        body = f"""<main id="main">
<header class="hero">
  {self.seal()}
  <p class="eyebrow mono">{esc(SOURCE)}</p>
  <h1 class="wordmark">{esc(SITE_TITLE)}</h1>
  <p class="lede">{esc(NOTICE)}</p>
  <dl class="stats">
    <div><dt>Topics</dt><dd>{self.manifest['topic_count']}</dd></div>
    <div><dt>Posts</dt><dd>{self.manifest['post_count']}</dd></div>
    <div><dt>Members</dt><dd>{stats.get('users_count', 0)}</dd></div>
    <div><dt>Span</dt><dd>{esc(span)}</dd></div>
  </dl>
</header>
<div class="wrap">
  <div class="controls">
    <label class="search">
      <span class="sr">Search the archive</span>
      <input id="q" type="search" placeholder="Search titles and post text..." autocomplete="off">
    </label>
    <div class="chips"><button class="chip on" data-cat="all">All</button>{chips}</div>
  </div>
  <p id="count" class="count mono" hidden></p>
  <div id="results" class="rows-wrap" hidden><ol class="rows" id="hits"></ol></div>
  <div id="browse">{sections}</div>
</div>
</main>
<script src="search.js" defer></script>"""
        open(f"{OUT}/index.html", "w").write(
            self.shell(0, f"{SITE_TITLE} — {SITE_SUB}", body, NOTICE, cls="home-page"))

    def category_pages(self):
        for c in self.cats.values():
            ts = [t for t in self.order if t.get("category_id") == c["id"]]
            if not ts:
                continue
            ts.sort(key=lambda t: t.get("created_at") or "", reverse=True)
            depth = 3
            body = f"""<header class="bar">
  <a class="home" href="{rel(depth)}">{esc(SITE_TITLE)}</a>
  <span class="bar-tag mono">Archived &middot; read only</span>
</header>
<main id="main" class="wrap">
  <h1 class="cat-h">{esc(c['name'])}</h1>
  <p class="lede small">{esc(plain(c.get('description_text') or c.get('description') or ''))}</p>
  <p class="count mono">{len(ts)} topics</p>
  <ol class="rows">{''.join(self.topic_row(t, depth, show_cat=False) for t in ts)}</ol>
</main>"""
            d = f"{OUT}/c/{c['slug']}/{c['id']}"
            os.makedirs(d, exist_ok=True)
            open(f"{d}/index.html", "w").write(
                self.shell(depth, f"{c['name']} — {SITE_TITLE}", body,
                           plain(c.get("description") or "")))

    def search_index(self):
        docs = []
        for t in self.order:
            cat = self.cats.get(t.get("category_id"), {})
            text = " ".join(plain(p.get("cooked"))
                            for p in t["post_stream"]["posts"] if not p.get("action_code"))
            docs.append({
                "i": t["id"],
                "s": t.get("slug"),
                "t": t.get("title"),
                "c": cat.get("id"),
                "cn": cat.get("name"),
                "d": (t.get("created_at") or "")[:10],
                "n": len([p for p in t["post_stream"]["posts"] if not p.get("action_code")]),
                "x": text[:4000],
            })
        json.dump(docs, open(f"{OUT}/search-index.json", "w"), separators=(",", ":"))
        return len(docs)

    def sitemap(self):
        """Keep the archived URLs indexable so existing inbound links, which are
        the whole point of preserving the URL structure, keep their ranking."""
        urls = [""] + [f"c/{c['slug']}/{c['id']}/" for c in self.cats.values()
                       if any(t.get("category_id") == c["id"] for t in self.order)]
        urls += [f"t/{t.get('slug')}/{t['id']}/" for t in self.order]
        body = "\n".join(
            f"  <url><loc>{BASE_URL}/{u}</loc></url>" for u in urls)
        open(f"{OUT}/sitemap.xml", "w").write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{body}\n</urlset>\n")
        open(f"{OUT}/robots.txt", "w").write(
            f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n")
        return len(urls)

    def run(self):
        os.makedirs(OUT, exist_ok=True)
        if os.path.isdir("assets"):
            shutil.copytree("assets", f"{OUT}/assets", dirs_exist_ok=True)
        for f in os.listdir("static"):
            src = f"static/{f}"
            if os.path.isdir(src):
                shutil.copytree(src, f"{OUT}/{f}", dirs_exist_ok=True)
            else:
                shutil.copy(src, f"{OUT}/{f}")
        for t in self.order:
            self.topic_page(t)
        self.category_pages()
        self.index_page()
        n = self.search_index()
        u = self.sitemap()
        shutil.copy("data/manifest.json", f"{OUT}/archive-manifest.json")
        print(f"rendered {len(self.order)} topics, {len(self.cats)} categories, "
              f"{n} search docs, {u} sitemap URLs into {OUT}/")


if __name__ == "__main__":
    Renderer().run()
