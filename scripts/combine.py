#!/usr/bin/env python3
"""Combine multiple M3U playlists into one.

- Adds source tag after channel name:  Channel Name (ott)
- Universal categories (group-title)
- Sorted by category, then A-Z by channel name
- Removes duplicate stream URLs
"""
import re
import sys
import time
import urllib.request

# ---------------------------------------------------------------- CONFIG
SOURCES = [
    ("ott",     "https://raw.githubusercontent.com/sm-monirulislam/SM-IPTV/refs/heads/main/ottpl_sm.m3u"),
    ("toffee",  "https://raw.githubusercontent.com/sm-monirulislam/Toffee-Auto-Update/refs/heads/main/toffee_playlist.m3u"),
    ("ayna",    "https://raw.githubusercontent.com/sm-monirulislam/AynaOTT_Auto_Update_Playlist/refs/heads/main/aynaott.m3u"),
    ("jagobd",  "https://raw.githubusercontent.com/sm-monirulislam/jago_bd_auto_update_playlist-/refs/heads/main/jago_bd_main.m3u"),
]

OUTPUT_FILE = "combined_playlist.m3u"

# ক্যাটাগরির ক্রম (প্লেয়ারে এই ক্রমে দেখাবে)
CATEGORY_ORDER = [
    "Bangla", "Indian Bangla", "Indian", "Sports", "News", "Movies",
    "Kids", "Music", "Entertainment", "Islamic", "Documentary",
    "International", "Others",
]

# ক্যাটাগরি নির্ধারণের নিয়ম (উপর থেকে নিচে, প্রথম মিললেই হবে)
# চ্যানেল নাম + সোর্সের মূল group-title দুটোই দেখা হয়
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

SORT_BY_CATEGORY_FIRST = True   # False করলে সব চ্যানেল একসাথে শুধু A-Z হবে
# ----------------------------------------------------------------------

ATTR_RE = re.compile(r'([\w\-\.]+)="([^"]*)"')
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
    """Return (duration, attrs(dict in order), name)."""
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
    header_attrs, channels, cur = {}, [], None
    for raw in text.splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.upper().startswith("#EXTM3U"):
            header_attrs = dict(ATTR_RE.findall(line))
        elif line.startswith("#EXTINF"):
            dur, attrs, name = parse_extinf(line)
            cur = {"dur": dur, "attrs": attrs, "name": name, "extras": [], "url": None}
        elif line.startswith("#"):
            if cur is not None:
                cur["extras"].append(line)      # #EXTVLCOPT, #KODIPROP, #EXTHTTP ...
        else:
            if cur is not None:
                cur["url"] = line
                channels.append(cur)
                cur = None
    return header_attrs, channels


def categorize(name, original_group):
    text = f"{original_group} {name}".lower()
    for cat, rx in COMPILED:
        if rx.search(text):
            return cat
    return "Others"


def sort_key(ch):
    clean = re.sub(r"^[^\w]+", "", ch["name"]).casefold()
    if SORT_BY_CATEGORY_FIRST:
        return (CATEGORY_ORDER.index(ch["category"]), clean)
    return (clean,)


def build_extinf(ch):
    attrs = {k: v for k, v in ch["attrs"].items() if k.lower() != "group-title"}
    parts = [f'{k}="{v.replace(chr(34), chr(39))}"' for k, v in attrs.items()]
    parts.append(f'group-title="{ch["category"]}"')
    return f'#EXTINF:{ch["dur"]} {" ".join(parts)},{ch["display"]}'


def main():
    all_channels, seen_urls, epg, failed = [], set(), None, []
    done_urls = set()

    for tag, url in SOURCES:
        if url in done_urls:
            continue
        done_urls.add(url)
        try:
            text = fetch(url)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::Failed to fetch [{tag}] {e}")
            failed.append(tag)
            continue

        header, channels = parse_playlist(text)
        epg = epg or header.get("url-tvg") or header.get("x-tvg-url")
        added = 0
        for ch in channels:
            if ch["url"] in seen_urls:
                continue
            seen_urls.add(ch["url"])
            suffix = f"({tag})"
            base = ch["name"] or ch["attrs"].get("tvg-name", "Unknown")
            ch["display"] = base if base.lower().endswith(suffix) else f"{base} {suffix}"
            ch["category"] = categorize(base, ch["attrs"].get("group-title", ""))
            all_channels.append(ch)
            added += 1
        print(f"[{tag}] {added} channels")

    # কোনো সোর্স ফেইল করলে পুরনো ফাইল অক্ষত রাখা হয় (চ্যানেল হারিয়ে না যাওয়ার জন্য)
    if failed or not all_channels:
        print(f"::warning::Skipped update. Failed sources: {failed or 'all empty'}")
        sys.exit(0)

    all_channels.sort(key=sort_key)

    out = ["#EXTM3U" + (f' url-tvg="{epg}"' if epg else "")]
    for ch in all_channels:
        out.append(build_extinf(ch))
        out.extend(ch["extras"])
        out.append(ch["url"])

    with open(OUTPUT_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print(f"Done: {len(all_channels)} channels -> {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
