#!/usr/bin/env python3

import os
import re
import sys
import logging
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

import requests

# =====================================================
# SPORT-KB.BOT CONFIGURATION
# =====================================================

BOT_NAME = "Sport-Kb.bot"
VERSION = "1.0.0"

API_URL = os.getenv("SPORT_API_URL", "").strip()
EPG_URL = os.getenv("SPORT_EPG_URL", "").strip()

OUTPUT_DIR = Path("output")
OUTPUT_FILE = OUTPUT_DIR / "kb_box_tv.m3u"

TIMEOUT = 15
WORKERS = 20

HEADERS = {
    "User-Agent": "Sport-Kb.bot/1.0.0",
    "Range": "bytes=0-2047"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# =====================================================
# SPORTS CHANNEL DATABASE
# =====================================================

CHANNELS = [
    "T Sports", "GTV", "Channel 9", "Maasranga TV",
    "Nagorik TV", "BTV",

    "Sony Sports Ten 1", "Sony Sports Ten 1 HD",
    "Sony Sports Ten 2", "Sony Sports Ten 2 HD",
    "Sony Sports Ten 3", "Sony Sports Ten 3 HD",
    "Sony Sports Ten 4", "Sony Sports Ten 5",
    "Sony SIX", "Sony SIX HD",

    "Star Sports 1", "Star Sports 1 HD",
    "Star Sports 2", "Star Sports 2 HD",
    "Star Sports 3",
    "Star Sports Select 1", "Star Sports Select 1 HD",
    "Star Sports Select 2", "Star Sports Select 2 HD",
    "Star Sports 1 Hindi", "Star Sports 1 Hindi HD",
    "Star Sports 2 Hindi", "Star Sports Khel",
    "Star Sports First", "Star Sports 1 Tamil",
    "Star Sports 1 Telugu", "Star Sports 1 Kannada",
    "Star Sports 1 Bangla",

    "Eurosport", "Eurosport HD",
    "Eurosport 2", "Eurosport 2 HD",
    "DD Sports",

    "Sports18 1", "Sports18 1 HD", "Sports18 Khel",

    "beIN Sports", "beIN Sports 1", "beIN Sports 2",
    "beIN Sports 3", "beIN Sports 4",
    "beIN Sports Xtra",
    "beIN Sports Premium 1",
    "beIN Sports Premium 2",
    "beIN Sports Premium 3",

    "ESPN", "ESPN HD", "ESPN 2", "ESPN 2 HD",
    "ESPN 3", "ESPN Deportes", "ESPN Australia",

    "Fox Sports", "Fox Sports 1", "Fox Sports 2",
    "Fox Sports 3", "Fox Sports 4", "Fox Sports 5",
    "Fox Sports 6", "Fox Cricket",

    "Sky Sports Main Event", "Sky Sports Football",
    "Sky Sports Cricket", "Sky Cricket",
    "Sky Sports Premier League", "Sky Sports F1",
    "Sky Sports Action", "Sky Sports Arena",
    "Sky Sports Mix", "Sky Sports Golf",
    "Sky Sports Tennis", "Sky Sports Racing",
    "Sky Sports News",

    "TNT Sports", "TNT Sports 1", "TNT Sports 2",
    "TNT Sports 3", "TNT Sports 4",

    "BT Sport 1", "BT Sport 2", "BT Sport 3",
    "BT Sport 4",

    "SuperSport", "SuperSport Cricket",
    "SuperSport Football", "SuperSport Premier League",
    "SuperSport Variety 1", "SuperSport Variety 2",
    "SuperSport Action", "SuperSport Rugby",
    "SuperSport Tennis", "SuperSport Golf",
    "SuperSport Motorsport",

    "Astro SuperSport", "Astro SuperSport 2",
    "Astro SuperSport 3", "Astro SuperSport 4",
    "Astro Cricket", "Astro Football", "Astro Arena",

    "SPOTV", "SPOTV 2", "Setanta Sports",
    "Sport TV", "Arena Sport", "Canal+ Sport",
    "Claro Sports",

    "Willow TV", "Willow Xtra", "Cricbuzz TV",
    "CricLife", "CricLife Max",

    "NBA TV", "NFL Network", "MLB Network",
    "NHL Network", "Tennis Channel", "Golf Channel",
    "Fight Network", "WWE Network", "UFC Fight Pass",

    "Red Bull TV", "F1 TV", "Motorsport TV",
    "Racing TV", "Olympic Channel", "FIFA+",
    "FIFA TV", "EDGEsport", "Extreme Sports Channel",
    "Stadium", "CBS Sports Network", "NBC Sports",
    "Bally Sports", "FanCode Sports", "Kayo Sports",
    "One Golf"
]

# =====================================================
# CHANNEL NAME NORMALIZATION
# =====================================================

def normalize(name):

    name = re.sub(r"\([^)]*\)", "", name or "")
    name = re.sub(r"\[[^]]*\]", "", name)

    name = re.sub(
        r"\b(4K|UHD|FHD|HD|SD|1080P|720P)\b",
        "",
        name,
        flags=re.I
    )

    return re.sub(
        r"[^a-z0-9]",
        "",
        name.lower()
    )


TARGET_MAP = {
    normalize(name): name
    for name in CHANNELS
}


def extract_name(extinf):

    if "," not in extinf:
        return ""

    return extinf.rsplit(",", 1)[-1].strip()


def match_channel(name):

    value = normalize(name)

    if value in TARGET_MAP:
        return TARGET_MAP[value]

    for key, original in TARGET_MAP.items():

        if value.startswith(key):

            suffix = value[len(key):]

            if len(suffix) <= 10:
                return original

    return None


# =====================================================
# DOWNLOAD SOURCE PLAYLIST
# =====================================================

def download_playlist():

    logging.info("Downloading IPTV source...")

    if not API_URL:

        raise RuntimeError(
            "SPORT_API_URL secret is missing!"
        )

    response = requests.get(
        API_URL,
        headers={
            "User-Agent": HEADERS["User-Agent"]
        },
        timeout=120
    )

    response.raise_for_status()

    return response.text


# =====================================================
# PARSE M3U PLAYLIST
# =====================================================

def parse_m3u(content):

    entries = []

    lines = content.replace("\r", "").split("\n")

    current = None

    for line in lines:

        line = line.strip()

        if line.startswith("#EXTINF:"):

            current = {
                "extinf": line,
                "name": extract_name(line),
                "extra": []
            }

        elif current and line.startswith("#"):

            current["extra"].append(line)

        elif current and line:

            current["url"] = line

            entries.append(current)

            current = None

    return entries


# =====================================================
# FIND REQUESTED CHANNELS
# =====================================================

def find_sports_channels(entries):

    selected = []

    for entry in entries:

        channel = match_channel(entry["name"])

        if not channel:
            continue

        url = entry.get("url", "").strip()

        if not url.startswith(("http://", "https://")):
            continue

        entry["canonical"] = channel

        selected.append(entry)

    # Remove duplicate URLs.

    unique = {}

    for entry in selected:

        unique.setdefault(
            entry["url"].strip(),
            entry
        )

    logging.info(
        "Matched channels: %s",
        len(unique)
    )

    return list(unique.values())


# =====================================================
# WORKING STREAM CHECK
# =====================================================

def check_stream(entry):

    url = entry["url"]

    try:

        with requests.get(
            url,
            headers=HEADERS,
            timeout=(8, TIMEOUT),
            stream=True,
            allow_redirects=True
        ) as response:

            if response.status_code not in (200, 206):
                return entry, False

            content_type = (
                response.headers.get(
                    "Content-Type", ""
                ).lower()
            )

            sample = next(
                response.iter_content(
                    chunk_size=2048
                ),
                b""
            )

            sample_lower = sample.lstrip().lower()

            if "text/html" in content_type:
                return entry, False

            if sample_lower.startswith(
                (b"<!doctype html", b"<html")
            ):
                return entry, False

            path = urlparse(url).path.lower()

            if path.endswith(".m3u8"):

                if (
                    b"#extm3u" not in sample_lower
                    and "mpegurl" not in content_type
                    and "vnd.apple" not in content_type
                ):

                    return entry, False

            if not sample:
                return entry, False

            return entry, True

    except requests.RequestException:

        return entry, False


# =====================================================
# CHECK ALL CHANNELS
# =====================================================

def check_all_channels(entries):

    working = []

    logging.info(
        "Checking %s streams...",
        len(entries)
    )

    with ThreadPoolExecutor(
        max_workers=WORKERS
    ) as executor:

        futures = [
            executor.submit(check_stream, entry)
            for entry in entries
        ]

        for future in as_completed(futures):

            entry, status = future.result()

            if status:

                working.append(entry)

                logging.info(
                    "WORKING: %s",
                    entry["canonical"]
                )

            else:

                logging.info(
                    "DEAD: %s",
                    entry["canonical"]
                )

    return working


# =====================================================
# GENERATE M3U PLAYLIST
# =====================================================

def generate_playlist(entries):

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Remove duplicate channel URLs.
    unique = {}

    for entry in entries:

        unique.setdefault(
            (entry["canonical"], entry["url"]),
            entry
        )

    entries = list(unique.values())

    channel_count = len(entries)

    updated = datetime.now(
        timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S UTC")

    # ================================================
    # CUSTOM HEADER
    # ================================================

    header = f"""#EXTM3U
# VERSION    : {VERSION}
# UPDATED    : {updated}
# CHANNELS   : {channel_count}
# FORMAT     : M3U8 (HLS)
# STATUS     : LIVE STREAMS
#
# MAKE BY    : Kallyan Biswas
# FACEBOOK   : www.facebook.com/kallyan.biswas.29
#
# TELEGRAM CHANNEL:
# https://t.me/iptvlinksm3u8
#
# TELEGRAM GROUP:
# https://t.me/+3jQXyzee8EBiMjE1
#
"""

    # EPG URL is inserted only when configured.
    if EPG_URL:

        header = header.replace(
            "#EXTM3U",
            f'#EXTM3U x-tvg-url="{EPG_URL}"',
            1
        )

    output = [header]

    # ================================================
    # ADD CHANNELS
    # ================================================

    seen = set()

    for entry in sorted(
        entries,
        key=lambda item: (
            item["canonical"].lower(),
            item["url"]
        )
    ):

        key = (
            entry["canonical"],
            entry["url"]
        )

        if key in seen:
            continue

        seen.add(key)

        extinf = entry["extinf"]

        # Sports category.
        if re.search(
            r'group-title="[^"]*"',
            extinf
        ):

            extinf = re.sub(
                r'group-title="[^"]*"',
                'group-title="Sports"',
                extinf
            )

        else:

            extinf = extinf.replace(
                "#EXTINF:-1",
                '#EXTINF:-1 group-title="Sports"',
                1
            )

        output.append(extinf)

        output.extend(entry["extra"])

        output.append(entry["url"])

    if not seen:

        raise RuntimeError(
            "No working channels found. "
            "Previous playlist preserved."
        )

    # ================================================
    # SAVE PLAYLIST
    # ================================================

    temp_file = OUTPUT_FILE.with_suffix(".tmp")

    temp_file.write_text(
        "\n".join(output) + "\n",
        encoding="utf-8"
    )

    temp_file.replace(OUTPUT_FILE)

    logging.info("===================================")

    logging.info("BOT: %s", BOT_NAME)

    logging.info("VERSION: %s", VERSION)

    logging.info("CHANNELS: %s", len(seen))

    logging.info("UPDATED: %s", updated)

    logging.info("OUTPUT: %s", OUTPUT_FILE)

    logging.info("UPDATE SUCCESSFUL")

    logging.info("===================================")


# =====================================================
# MAIN
# =====================================================

def main():

    logging.info(
        "Starting %s",
        BOT_NAME
    )

    content = download_playlist()

    entries = parse_m3u(content)

    selected = find_sports_channels(entries)

    if not selected:

        raise RuntimeError(
            "No requested sports channels found."
        )

    working = check_all_channels(selected)

    generate_playlist(working)


if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        logging.exception(
            "UPDATE FAILED: %s",
            error
        )

        sys.exit(1)
