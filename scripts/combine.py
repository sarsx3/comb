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
INFO_GROUP = "ℹ️ Playlist Info"
INFO_URL = "https://example.com/info"        # ডামি লিংক (প্লে হবে না)
SHOW_CATEGORY_COUNTS = True                  # ক্যাটাগরি অনুযায়ী সংখ্যা দেখাবে
UPDATE_INTERVAL_TEXT = "Every 5 minutes"
TZ = timezone(timedelta(hours=6), "BDT")     # বাংলাদেশ সময়

# True  = প্রতি রানে সময় আপডেট হবে (প্রতি ৫ মিনিটে একটা commit হবে)
# False = শুধু চ্যানেল বদলালে ফাইল ও সময় আপডেট হবে (commit কম হবে)
ALWAYS_UPDATE_TIME = True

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
    return duration,
