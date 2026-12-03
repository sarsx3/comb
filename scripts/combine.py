#!/usr/bin/env python3
"""Combine multiple M3U playlists into one, with a built-in info section.

- Source tag after channel name:  Channel Name (ott)
- Universal categories (group-title)
- Sorted by category, then A-Z
- Removes duplicate stream URLs
- "Playlist Info" group at the top: totals, per-source counts, last update time
- If a source fails, its previous channels are kept (marked in info)
"""
import hashlib
import re
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

# ---------------------------------------------------------------- CONFIG
SOURCES = [
    ("ott",     "https://raw.githubusercontent.com/sm-monirulislam/SM-IPTV/refs/heads/main/ottpl_sm.m3u"),
    ("toffee",  "https://raw.githubusercontent.com/sm-monirulislam/Toffee-Auto-Update/refs/heads/main/toffee_playlist.m3u"),
    ("ayna",    "https://raw.githubusercontent.com/sm-monirulislam/AynaOTT_Auto_Update_Playlist/refs/heads/main/aynaott.m3u"),
    ("jagobd",  "https://raw.githubusercontent.com/sm-monirulislam/jago_bd_auto_update_playlist-/refs/heads/main/jago_bd_main.m3u"),
]

OUTPUT_FILE = "combined_playlist.m3u"

# ---- Info section settings
INFO_GROUP = "ℹ️ Playlist Info"              # শুধু পুরোনো info চ্যানেল বাদ দেওয়ার জন্য
HEADER_VERSION = "v2"                        # হেডারের ডিজাইন বদলালে এটা বদলান, তাহলে ফাইল নতুন করে লেখা হবে
SHOW_CATEGORY_COUNTS = True                  # ক্যাটাগরি অনুযায়ী সংখ্যা দেখাবে
UPDATE_INTERVAL_TEXT = "Every 1 minute"
TZ = timezone(timedelta(hours=6), "BDT")     # বাংলাদেশ সময়

# True  = প্রতি রানে সময় আপডেট হবে (প্রতি রানেই একটা commit হবে -> রেপো ফুলে যায়!)
# False = শুধু চ্যানেল বদলালে ফাইল ও সময় আপডেট হবে (commit কম হবে) <- রেকমেন্ডেড
ALWAYS_UPDATE_TIME = False

CATEGORY_ORDER = [
    "Bangla", "Indian Bangla", "Indian", "Sports", "News", "Movies",
    "Kids", "Music", "Entertainment", "Islamic", "Documentary",
    "International", "Others",
]

RULES = [
    ("Sports", ["sport", "cricket", "football", "ipl", "wwe", "espn", "t sports",
                "tsports", "gazi", "bein", "eurosport", "fifa", "golf", "tennis",
                "nba", "willow", "ten 1", "ten 2", "ten 3", "sony ten", "dd sports",
                "fancode", "bpl", "match"]),
    ("Kids", ["kid", "cartoon", "nick", "pogo", "disney", "hungama", "sonic",
              "toon", "baby", "junior", "animax", "boomerang", "chutti", "duronto",
              "children", "animation"]),
    ("News", ["news", "jamuna", "somoy", "ekattor", "channel 24", "dbc", "aaj tak",
              "abp", "ndtv", "republic", "cnn", "bbc", "al jazeera", "aljazeera",
              "dw ", "zee 24", "tv9", "india today", "mirror now", "times now",
              "r tv", "bangla vision news", "ekhon", "sangbad"]),
    ("Movies", ["movie", "cinema", "film", "hbo", "flix", "zee cinema", "star gold",
                "sony max", "b4u movies", "&pictures", "and pictures", "&flix",
                "sony pix", "utv", "bioscope", "wb ", "cineplex", "action", "thriller"]),
    ("Music", ["music", "gaan", "9xm", "mtv", "zing", "radio", "bangla music",
               "b4u music", "songs", "city music", "sangeet"]),
    ("Islamic", ["islam", "quran", "makkah", "madina", "peace tv", "madani", "deen",
                 "hadith", "ahlebait", "sunnah", "religious", "mecca", "iqra",
                 "saudi", "huda", "noor"]),
    ("Documentary", ["discovery", "nat geo", "national geographic", "animal planet",
                     "history", "tlc", "documentary", "fox life", "knowledge",
                     "travelxp", "science", "nature", "wild"]),
    ("Indian Bangla", ["zee bangla", "star jalsha", "jalsha", "colors bangla",
                       "sony aath", "aakash aath", "sun bangla", "kolkata",
                       "bengali", "zee bangla cinema", "enterr10 bangla", "dd bangla",
                       "republic bangla", "abp ananda", "24 ghanta", "mahuaa",
                       "tarang bangla", "indian bangla", "india bangla"]),
    ("Bangla", ["bangla", "bangladesh", "bd ", " bd", "ntv", "rtv", "btv", "atn",
                "channel i", "channel s", "gtv", "boishakhi", "maasranga", "asian tv",
                "deepto", "mohona", "nagorik", "banglavision", "bijoy", "ekushey",
                "my tv", "desh tv", "dhaka", "sa tv", "jago"]),
    ("Indian", ["india", "hindi", "star plus", "star bharat", "sony", "colors",
                "zee tv", "&tv", "sab", "life ok", "dangal", "sun tv", "tamil",
                "telugu", "malayalam", "kannada", "marathi", "punjabi", "gujarati",
                "bhojpuri", "odia", "zee", "star utsav", "star "]),
    ("International", ["english", "international", "hollywood", "usa", "uk",
                       "arabic", "turkish", "korean", "chinese", "pakistan",
                       "urdu", "world", "fox", "axn", "comedy central", "cbs", "nbc"]),
    ("Entertainment", ["entertain", "general", "drama", "serial", "lifestyle",
                       "comedy", "reality"]),
]

SORT_BY_CATEGORY_FIRST = True
# ----------------------------------------------------------------------

ATTR_RE = re.compile(r'([\w\-\.]+)="([^"]*)"')
HASH_RE = re.compile(r"^# content-hash: (\w+)", re.M)
COMPILED = [
    (cat, re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(k) for k in kws) + ")"))
    for cat, kws in RULES
]


def fetch(url, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PlaylistCombiner)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", errors="ignore")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url} -> {last}")


def parse_extinf(line):
    body = line[len("#EXTINF:"):]
    last_quote = body.rfind('"')
    comma = body.find(",", last_quote + 1 if last_quote >= 0 else 0)
    if comma == -1:
        return "-1", {}, body.strip()
    head, name = body[:comma], body[comma + 1:].strip()
    m = re.match(r"\s*(-?\d+(?:\.\d+)?)", head)
    duration = m.group(1) if m else "-1"
    attrs = dict(ATTR_RE.findall(head))
    return duration, attrs, name


def parse_playlist(text):
    """M3U টেক্সট থেকে চ্যানেলের তালিকা বের করে।"""
    entries, pending, extras = [], None, []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            pending, extras = parse_extinf(line), []
        elif line.startswith("#"):
            if pending is not None and not line.startswith("#EXTM3U"):
                extras.append(line)  # #EXTVLCOPT, #KODIPROP ইত্যাদি
        elif pending is not None:
            dur, attrs, name = pending
            entries.append({"dur": dur, "attrs": attrs, "name": name,
                            "extras": extras, "url": line})
            pending, extras = None, []
    return entries


def categorize(name, orig_group):
    for text in (name.lower(), (orig_group or "").lower()):
        text = " " + text + " "
        for cat, rx in COMPILED:
            if rx.search(text):
                return cat
    return "Others"


def load_previous():
    """আগের আউটপুট থেকে সোর্স-ভিত্তিক চ্যানেল (সোর্স ফেইল করলে কাজে লাগে)।"""
    try:
        with open(OUTPUT_FILE, encoding="utf-8") as f:
            old = parse_playlist(f.read())
    except FileNotFoundError:
        return {}
    by_src = {}
    for e in old:
        if e["attrs"].get("group-title") == INFO_GROUP:
            continue
        m = re.search(r"\(([\w\-]+)\)\s*$", e["name"])
        if m:
            by_src.setdefault(m.group(1), []).append(e)
    return by_src


def render_entry(e):
    attrs = {k: v for k, v in e["attrs"].items() if k != "group-title"}
    attrs["group-title"] = e["cat"]
    attr_txt = " ".join(f'{k}="{v}"' for k, v in attrs.items())
    lines = [f'#EXTINF:{e["dur"]} {attr_txt},{e["name"]}']
    lines += e["extras"]
    lines.append(e["url"])
    return "\n".join(lines)


def build_header(entries, stats, now, new_hash):
    """ফাইলের শুরুতে # কমেন্ট আকারে সুন্দর তথ্য-ব্লক (প্লেয়ার এটা ইগনোর করে)।"""
    line = "=" * 56
    sub = "-" * 56
    rows = [
        line,
        "  COMBINED PLAYLIST - INFO",
        line,
        f"  Last Update    : {now}",
        f"  Auto Update    : {UPDATE_INTERVAL_TEXT}",
        f"  Total Channels : {len(entries)}",
        "",
        "  SOURCES",
        sub,
    ]
    width = max(len(t) for t, _ in SOURCES)
    for tag, _ in SOURCES:
        count, status = stats[tag]
        note = "" if status == "ok" else "   <-- FAILED, old channels kept"
        rows.append(f"  {tag.ljust(width)} : {str(count).rjust(4)}{note}")
    if SHOW_CATEGORY_COUNTS:
        cnt = Counter(e["cat"] for e in entries)
        cats = [c for c in CATEGORY_ORDER + sorted(set(cnt) - set(CATEGORY_ORDER)) if cnt.get(c)]
        w = max(len(c) for c in cats)
        rows += ["", "  CATEGORIES", sub]
        rows += [f"  {c.ljust(w)} : {str(cnt[c]).rjust(4)}" for c in cats]
    rows.append(line)
    return "\n".join("# " + r if r else "#" for r in rows) + f"\n# content-hash: {new_hash}\n"


def main():
    previous = load_previous()
    seen_urls, entries = set(), []
    stats = {}  # src -> (count, status)

    for tag, url in SOURCES:
        try:
            text = fetch(url)
            parsed = parse_playlist(text)
            if not parsed:
                raise RuntimeError("no channels found in source")
            added = 0
            for e in parsed:
                if e["url"] in seen_urls:
                    continue
                seen_urls.add(e["url"])
                e["cat"] = categorize(e["name"], e["attrs"].get("group-title"))
                e["name"] = f"{e['name']} ({tag})"
                e["src"] = tag
                entries.append(e)
                added += 1
            stats[tag] = (added, "ok")
            print(f"[ok]   {tag}: {added} channels")
        except Exception as exc:  # noqa: BLE001
            old = previous.get(tag, [])
            kept = 0
            for e in old:
                if e["url"] in seen_urls:
                    continue
                seen_urls.add(e["url"])
                e["cat"] = e["attrs"].get("group-title", "Others")
                e["src"] = tag
                entries.append(e)
                kept += 1
            stats[tag] = (kept, "FAILED - old kept")
            print(f"[FAIL] {tag}: {exc} (kept {kept} old channels)", file=sys.stderr)

    if not any(st == "ok" for _, st in stats.values()):
        print("All sources failed - leaving the playlist untouched.", file=sys.stderr)
        sys.exit(1)

    def sort_key(e):
        cat_i = CATEGORY_ORDER.index(e["cat"]) if e["cat"] in CATEGORY_ORDER else len(CATEGORY_ORDER)
        name = e["name"].lower()
        return (cat_i, name) if SORT_BY_CATEGORY_FIRST else (name, cat_i)

    entries.sort(key=sort_key)
    body = "\n".join(render_entry(e) for e in entries)
    new_hash = hashlib.sha256((HEADER_VERSION + body).encode("utf-8")).hexdigest()[:16]

    # চ্যানেল না বদলালে ফাইল ছোঁয়া হবে না -> অযথা commit হবে না
    if not ALWAYS_UPDATE_TIME:
        try:
            with open(OUTPUT_FILE, encoding="utf-8") as f:
                m = HASH_RE.search(f.read())
            if m and m.group(1) == new_hash:
                print("No channel changes - file left as is.")
                return
        except FileNotFoundError:
            pass

    now = datetime.now(TZ).strftime("%Y-%m-%d %I:%M %p %Z")
    out = "#EXTM3U\n" + build_header(entries, stats, now, new_hash) + body + "\n"
    with open(OUTPUT_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(out)
    print(f"Written {OUTPUT_FILE}: {len(entries)} channels @ {now}")


if __name__ == "__main__":
    main()
