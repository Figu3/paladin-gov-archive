# Paladin Governance Forum Archive

A frozen, self-contained static mirror of **gov.paladin.vote**, the Paladin DAO
governance forum, captured before the Discourse subscription was cancelled.

173 topics, 1,645 posts, 2021 to 2025. No database, no server, no JavaScript
framework, no external requests.

## Why this exists

Paladin DAO has wound down. The forum holds the full public record of every
PIP, PGM, PIR and PEP: the proposals, the debates and the outcomes. Cancelling
the Discourse plan would have taken all of it offline, along with every inbound
link from Snapshot, Twitter, docs and third-party write-ups.

## What was preserved

| | |
|---|---|
| Topics | 173 |
| Posts | 1,645 (1,624 replies + 21 status actions) |
| Categories | 17, including the `Approved` / `Unapproved` sub-categories |
| Uploads | 666 images and files, 19 MB, all rehosted locally |
| Members represented | 164 |

**URLs are preserved exactly**, so every link ever shared still resolves:

```
/t/<slug>/<id>/        topic
/t/<slug>/<id>/<n>/    permalink to a single post
/t/<id>/               slugless topic link
/c/<slug>/<id>/        category
```

## What is not here

The public API only exposes what an anonymous visitor can see. The live forum
reported 178 topics and 2,203 posts, so roughly **5 topics and 579 posts are
absent**: private messages, deleted topics, and any staff-only category. Every
absent topic id returns 404 to anonymous users, so nothing publicly visible was
missed, but that content exists **only in the Discourse backup**, not here.

Two `onebox` favicons hosted on another forum's CDN returned 403 and could not
be rehosted; they render as a transparent pixel rather than a permanent request
to a host that may disappear.

## Design

Content, not chrome. A public record should read like one.

- Warm paper light theme, true dark theme, print stylesheet.
- Fraunces / Newsreader / IBM Plex Mono, all SIL OFL, **vendored locally**.
  Hotlinking Google Fonts would send every reader's IP to Google, which is a
  GDPR problem for an EU DAO's public archive.
- Client-side full-text search over titles and post bodies, loaded on first
  interaction. Deep-linkable via `/?q=PIP-33`.
- No cookies, no analytics, no third-party requests of any kind.

## Rebuilding

```bash
python3 tools/fetch.py --site https://gov.paladin.vote --out data
```

```bash
python3 tools/assets.py
```

```bash
python3 tools/fonts.py
```

```bash
python3 tools/render.py
```

`fetch.py` and `assets.py` only work while the source forum is online. After
shutdown, `data/` and `assets/` in this repo are the source of truth and
`render.py` alone rebuilds the whole site from them.

| Path | What it is |
|---|---|
| `data/` | Machine-readable JSON dump: one file per topic, full post streams |
| `assets/` | Every rehosted upload and avatar |
| `static/` | CSS, search JS, vendored fonts |
| `site/` | The built archive, deployable as-is |
| `tools/` | The four pipeline steps |

## Deploying

`site/` is plain static files with no build step. Point Cloudflare Pages,
GitHub Pages, S3 or any static host at it and map `gov.paladin.vote` to it.
Keeping that hostname is what makes the preserved URLs actually work; the
domain renewal is the only remaining recurring cost.

## Integrity

The build is verified against these invariants, all currently passing:

- Every topic's post stream matches its declared `posts_count`.
- 2,009 generated pages contain **zero** broken internal links.
- **Zero** references to `gov.paladin.vote` or `discourse-cdn.com` remain, so
  nothing breaks when the subscription lapses.
- Topic coverage cross-checked against the forum's own `sitemap.xml`.

## Licence

The tooling in `tools/` and `static/` is MIT.

Forum content in `data/`, `assets/` and `site/` remains the work of its
respective authors and is reproduced here as a public governance record, in the
same form in which it was already publicly readable. Fonts in `static/fonts/`
are SIL Open Font License 1.1; see the `OFL-*.txt` files alongside them.
