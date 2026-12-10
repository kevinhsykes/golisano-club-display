#!/usr/bin/env python3
"""Market-wide (systematic risk) headlines -> web/data/market-news.json, for the TV's news ticker.

The topics, their keywords and the feeds they search are in data/source/market-topics.json, so a
topic is added or changed there, not here. Two kinds of free feed, neither needs an account or key:
- Federal Reserve press releases on monetary policy (federalreserve.gov/feeds). Public domain; the Board
  asks to be cited as the source, so the pages credit "Federal Reserve".
- Yahoo Finance's per-symbol RSS for market symbols (^TNX, ^GSPC, ^VIX, CL=F, DX-Y.NYB). Same terms as the
  holdings' headlines (tools/snapshot_news.py): titles unchanged, credit Yahoo, link to the article, no ads.

Every title is kept exactly as the feed gave it, apart from outer whitespace. A Yahoo item is kept only when
its title matches a topic keyword, is not a buy/sell tip or listicle ("exclude" in the topics file) or a
market-research press release, and is no older than keep_days. Each item gets the first topic it matches.

Failures are quiet, as in snapshot_news.py: a feed that fails keeps its previous items (until they age
out) and is listed in `feeds_failed`; if every feed fails the previous file is kept and the exit code is
non-zero (the workflow ignores it).
"""
import datetime
import json
import re
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import snapshot_news as sn  # noqa: E402  (shares the fetch guard, date parsing and dedupe)

TOPICS = ROOT / "data" / "source" / "market-topics.json"
OUT = ROOT / "web" / "data" / "market-news.json"
SCHEMA = "market-news.v1"
PAUSE = 1.0


def load_config(path=TOPICS):
    """The topics file, with each keyword list compiled to one whole-word, case-insensitive pattern."""
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    for t in cfg["topics"]:
        missing = [f for f in t["feeds"] if f not in cfg["feeds"]]
        if missing:
            raise ValueError(f"topic {t['id']}: unknown feed {missing}")
        t["match"] = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(t["keywords"]) + r")(?![A-Za-z0-9])", re.I)
    cfg["exclude_re"] = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(cfg.get("exclude") or ["(?!)"]) + r")(?![A-Za-z0-9])", re.I)
    return cfg


def topic_for(title, feed_id, cfg):
    """The first topic that searches this feed and whose keywords the title matches (or that takes every
    item of an official feed). None for tips, listicles, press releases and off-topic titles."""
    official = cfg["feeds"][feed_id].get("all_items")
    if not official and (cfg["exclude_re"].search(title) or sn._NOISE.search(title)):
        return None
    for t in cfg["topics"]:
        if feed_id in t["feeds"] and (official or t["match"].search(title)):
            return t
    return None


def parse_feed(xml_bytes, feed_id, cfg, now):
    """Items of one feed that pass the filters. Raises for a page that is not an RSS feed."""
    root = ET.fromstring(xml_bytes)
    if root.tag != "rss":                 # a block or error page that happens to be XML is a failure, not "no news"
        raise ValueError(f"not an RSS feed (<{root.tag}>)")
    cutoff = now - datetime.timedelta(days=cfg.get("keep_days", 4))
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        when = sn.parse_date(it.findtext("pubDate"))
        if not title or not when or urllib.parse.urlparse(link).scheme != "https":
            continue
        if when < cutoff or when > now + datetime.timedelta(hours=1):
            continue
        t = topic_for(title, feed_id, cfg)
        if t is None:
            continue
        row = {"topic": t["id"], "label": t["label"], "title": title, "link": link,
               "published_utc": sn.iso(when), "source": cfg["feeds"][feed_id]["source"], "feed": feed_id}
        pub = (it.findtext("source") or "").strip()
        if pub:
            row["publisher"] = pub
        out.append(row)
    return out


def cap(rows, per_topic):
    """Newest first, one row per link and per title, at most `per_topic` per topic and source, so news
    stories never crowd out the official release (the Fed's own statement) they are about."""
    count, out = {}, []
    for r in sn.dedupe(rows):
        key = (r["topic"], r.get("source"))
        if count.get(key, 0) < per_topic:
            count[key] = count.get(key, 0) + 1
            out.append(r)
    return out


def merge(previous, fresh, failed, cfg, now):
    """Fresh items, plus previous items of feeds that failed (still inside the age window and still a topic)."""
    cutoff = sn.iso(now - datetime.timedelta(days=cfg.get("keep_days", 4)))
    ids = {t["id"] for t in cfg["topics"]}
    kept = [i for i in previous if i.get("feed") in failed and i.get("topic") in ids and str(i.get("published_utc", "")) >= cutoff]
    return cap(fresh + kept, cfg.get("per_topic", 3))


def main(fetch=sn.get, pause=PAUSE, config=TOPICS):
    cfg = load_config(config)
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        previous = []
    used = [f for f in cfg["feeds"] if any(f in t["feeds"] for t in cfg["topics"])]
    fresh, failed = [], []
    for n, f in enumerate(used):
        if n:
            time.sleep(pause)
        try:
            fresh += parse_feed(fetch(cfg["feeds"][f]["url"]), f, cfg, now)
        except Exception as e:
            print(f"{f}: {type(e).__name__}: {e}")
            failed.append(f)
    if len(failed) == len(used):
        sys.exit("no market feed could be read; previous file kept")
    doc = {"schema": SCHEMA, "checked_at_utc": sn.iso(now),
           "sources": sorted({cfg["feeds"][f]["source"] for f in used if f not in failed}),
           "feeds_failed": failed,
           "topics": [{"id": t["id"], "label": t["label"]} for t in cfg["topics"]],
           "items": merge(previous, fresh, set(failed), cfg, now)}
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    print(f"{len(doc['items'])} market headlines from {len(used) - len(failed)} feeds; failed: {failed or 'none'}")


if __name__ == "__main__":
    main()
