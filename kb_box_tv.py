#!/usr/bin/env python3

import os
import re
import sys
import logging
import hashlib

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

OUTPUT_DIR = Path("output")
OUTPUT_FILE = OUTPUT_DIR / "kb_box_tv.m3u"

TIMEOUT = 15
WORKERS = 20

DEFAULT_LOGO = (
    "https://raw.githubusercontent.com/"
    "Mrbotrx/Mrbotrx/refs/heads/main/"
    "IPTV_LINKS_LOGO.jpg"
)

PERMANENT_CHANNEL = {
    "name": "IPTV LINKS x KB",
    "url": (
        "https://github.com/Mrbotrx/Mrbotrx/"
        "raw/refs/heads/main/IPTV_LINKS_VIDEO.mp4"
    ),
    "logo": DEFAULT_LOGO,
    "id": "iptv-links-x-kb"
}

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

    "T Sports",
    "GTV",
    "Channel 9",
    "Maasranga TV",
    "Nagorik TV",
    "BTV",

    "Sony Sports Ten 1",
    "Sony Sports Ten 1 HD",
    "Sony Sports Ten 2",
    "Sony Sports Ten 2 HD",
    "Sony Sports Ten 3",
    "Sony Sports Ten 3 HD",
    "Sony Sports Ten 4",
    "Sony Sports Ten 5",
    "Sony SIX",
    "Sony SIX HD",

    "Star Sports 1",
    "Star Sports 1 HD",
    "Star Sports 2",
    "Star Sports 2 HD",
    "Star Sports 3",
    "Star Sports Select 1",
    "Star Sports Select 1 HD",
    "Star Sports Select 2",
    "Star Sports Select 2 HD",
    "Star Sports 1 Hindi",
    "Star Sports 1 Hindi HD",
    "Star Sports 2 Hindi",
    "Star Sports Khel",
    "Star Sports First",
    "Star Sports 1 Tamil",
    "Star Sports 1 Telugu",
    "Star Sports 1 Kannada",
    "Star Sports 1 Bangla",

    "Eurosport",
    "Eurosport HD",
    "Eurosport 2",
    "Eurosport 2 HD",
    "DD Sports",

    "Sports18 1",
    "Sports18 1 HD",
    "Sports18 Khel",

    "beIN Sports",
    "beIN Sports 1",
    "beIN Sports 2",
    "beIN Sports 3",
    "beIN Sports 4",
    "beIN Sports Xtra",
    "beIN Sports Premium 1",
    "beIN Sports Premium 2",
    "beIN Sports Premium 3",

    "ESPN",
    "ESPN HD",
    "ESPN 2",
    "ESPN 2 HD",
    "ESPN 3",
    "ESPN Deportes",
    "ESPN Australia",

    "Fox Sports",
    "Fox Sports 1",
    "Fox Sports 2",
    "Fox Sports 3",
    "Fox Sports 4",
    "Fox Sports 5",
    "Fox Sports 6",
    "Fox Cricket",

    "Sky Sports Main Event",
    "Sky Sports Football",
    "Sky Sports Cricket",
    "Sky Cricket",
    "Sky Sports Premier League",
    "Sky Sports F1",
    "Sky Sports Action",
    "Sky Sports Arena",
    "Sky Sports Mix",
    "Sky Sports Golf",
    "Sky Sports Tennis",
    "Sky Sports Racing",
    "Sky Sports News",

    "TNT Sports",
    "TNT Sports 1",
    "TNT Sports 2",
    "TNT Sports 3",
    "TNT Sports 4",

    "BT Sport 1",
    "BT Sport 2",
    "BT Sport 3",
    "BT Sport 4",

    "SuperSport",
    "SuperSport Cricket",
    "SuperSport Football",
    "SuperSport Premier League",
    "SuperSport Variety 1",
    "SuperSport Variety 2",
    "SuperSport Action",
    "SuperSport Rugby",
    "SuperSport Tennis",
    "SuperSport Golf",
    "SuperSport Motorsport",

    "Astro SuperSport",
    "Astro SuperSport 2",
    "Astro SuperSport 3",
    "Astro SuperSport 4",
    "Astro Cricket",
    "Astro Football",
    "Astro Arena",

    "SPOTV",
    "SPOTV 2",
    "Setanta Sports",
    "Sport TV",
    "Arena Sport",
    "Canal+ Sport",
    "Claro Sports",

    "Willow TV",
    "Willow Xtra",
    "Cricbuzz TV",
    "CricLife",
    "CricLife Max",

    "NBA TV",
    "NFL Network",
    "MLB Network",
    "NHL Network",
    "Tennis Channel",
    "Golf Channel",
    "Fight Network",
    "WWE Network",
    "UFC Fight Pass",

    "Red Bull TV",
    "F1 TV",
    "Motorsport TV",
    "Racing TV",
    "Olympic Channel",
    "FIFA+",
    "FIFA TV",
    "EDGEsport",
    "Extreme Sports Channel",
    "Stadium",
    "CBS Sports Network",
    "NBC Sports",
    "Bally Sports",
    "FanCode Sports",
    "Kayo Sports",
    "One Golf"

]


# =====================================================
# CHANNEL ID GENERATOR
# =====================================================

def make_channel_id(name):

    value = name.lower()

    value = re.sub(
        r"[^a-z0-9]+",
        "-",
        value
    ).strip("-")

    return value + ".kb"


# =====================================================
# CHANNEL NAME NORMALIZATION
# =====================================================

def normalize(name):

    name = re.sub(
        r"\([^)]*\)",
        "",
        name or ""
    )

    name = re.sub(
        r"\[[^]]*\]",
        "",
        name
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

    # Exact matching first.
    if value in TARGET_MAP:
        return TARGET_MAP[value]

    # Allow small feed/country suffixes.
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
# PARSE M3U
# =====================================================

def parse_m3u(content):

    entries = []

    lines = content.replace(
        "\r", ""
    ).split("\n")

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
# FIND SPORTS CHANNELS
# =====================================================

def find_sports_channels(entries):

    selected = []

    for entry in entries:

        channel = match_channel(
            entry["name"]
        )

        if not channel:
            continue

        url = entry.get(
            "url", ""
        ).strip()

        if not url.startswith(
            ("http://", "https://")
        ):
            continue

        entry["canonical"] = channel

        selected.append(entry)

    # Duplicate URL removal.

    unique = {}

    for entry in selected:

        unique.setdefault(
            entry["url"],
            entry
        )

    logging.info(
        "Matched channels: %s",
        len(unique)
    )

    return list(unique.values())


# =====================================================
# CHECK STREAM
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

            if response.status_code not in (
                200, 206
            ):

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

            # Reject HTML pages.

            if "text/html" in content_type:
                return entry, False

            if sample_lower.startswith(
                (b"<!doctype html", b"<html")
            ):

                return entry, False

            path = urlparse(url).path.lower()

            # HLS validation.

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
# WORKING CHANNEL FILTER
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
            executor.submit(
                check_stream,
                entry
            )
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
# LOGO VALIDATION
# =====================================================

LOGO_CACHE = {}


def logo_available(url):

    if not url:
        return False

    if url in LOGO_CACHE:
        return LOGO_CACHE[url]

    try:

        response = requests.get(
            url,
            headers={
                "User-Agent": HEADERS["User-Agent"],
                "Range": "bytes=0-31"
            },
            timeout=8,
            stream=True
        )

        with response:

            content_type = (
                response.headers.get(
                    "Content-Type", ""
                ).lower()
            )

            valid = (
                response.status_code in (200, 206)
                and not content_type.startswith("text/html")
            )

        LOGO_CACHE[url] = valid

        return valid

    except requests.RequestException:

        LOGO_CACHE[url] = False

        return False


def get_logo(entry):

    extinf = entry["extinf"]

    match = re.search(
        r'tvg-logo="([^"]*)"',
        extinf
    )

    logo = match.group(1) if match else ""

    if logo and logo_available(logo):
        return logo

    logging.info(
        "Using default logo: %s",
        entry["canonical"]
    )

    return DEFAULT_LOGO


# =====================================================
# UPDATE EXTINF ATTRIBUTES
# =====================================================

def set_attribute(extinf, key, value):

    escaped = value.replace('"', "&quot;")

    pattern = (
        r'(?<![\w-])'
        + re.escape(key)
        + r'="[^"]*"'
    )

    replacement = f'{key}="{escaped}"'

    if re.search(pattern, extinf):

        return re.sub(
            pattern,
            replacement,
            extinf,
            count=1
        )

    prefix, separator, title = extinf.partition(",")

    if not separator:

        return extinf

    prefix += f' {replacement}'

    return prefix + separator + title


# =====================================================
# PREPARE CHANNEL ENTRY
# =====================================================

def prepare_channel(entry):

    name = entry["canonical"]

    channel_id = make_channel_id(name)

    logo = get_logo(entry)

    extinf = entry["extinf"]

    # Every channel gets a unique ID.

    extinf = set_attribute(
        extinf,
        "tvg-id",
        channel_id
    )

    # Channel name.

    extinf = set_attribute(
        extinf,
        "tvg-name",
        name
    )

    # Channel logo.

    extinf = set_attribute(
        extinf,
        "tvg-logo",
        logo
    )

    # Sports category.

    extinf = set_attribute(
        extinf,
        "group-title",
        "Sports"
    )

    # Use canonical channel name.

    prefix, _, _ = extinf.partition(",")

    extinf = prefix + "," + name

    return extinf


# =====================================================
# PERMANENT CHANNEL
# =====================================================

def permanent_channel():

    name = PERMANENT_CHANNEL["name"]

    channel_id = PERMANENT_CHANNEL["id"]

    logo = PERMANENT_CHANNEL["logo"]

    extinf = (
        '#EXTINF:-1 '
        f'tvg-id="{channel_id}" '
        f'tvg-name="{name}" '
        f'tvg-logo="{logo}" '
        'group-title="Sports",'
        f'{name}'
    )

    return {
        "extinf": extinf,
        "url": PERMANENT_CHANNEL["url"]
    }


# =====================================================
# GENERATE M3U PLAYLIST
# =====================================================

def generate_playlist(entries):

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    output = []

    seen_urls = set()

    # Prepare normal working channels.

    prepared = []

    for entry in sorted(
        entries,
        key=lambda item: item["canonical"].lower()
    ):

        url = entry["url"].strip()

        if url in seen_urls:
            continue

        seen_urls.add(url)

        extinf = prepare_channel(entry)

        prepared.append({
            "extinf": extinf,
            "url": url
        })

    # Permanent channel is always included.

    permanent = permanent_channel()

    prepared.append(permanent)

    # Count all output entries, including permanent channel.

    channel_count = len(prepared)

    updated = datetime.now(
        timezone.utc
    ).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )

    # =================================================
    # HEADER
    # =================================================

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

    output.append(header)

    # =================================================
    # ADD CHANNELS
    # =================================================

    for entry in prepared:

        output.append(
            entry["extinf"]
        )

        output.append(
            entry["url"]
        )

    # =================================================
    # SAVE PLAYLIST
    # =================================================

    temp_file = OUTPUT_FILE.with_suffix(
        ".tmp"
    )

    temp_file.write_text(
        "\n".join(output) + "\n",
        encoding="utf-8"
    )

    temp_file.replace(
        OUTPUT_FILE
    )

    logging.info(
        "======================================"
    )

    logging.info(
        "BOT: %s",
        BOT_NAME
    )

    logging.info(
        "VERSION: %s",
        VERSION
    )

    logging.info(
        "WORKING CHANNELS: %s",
        len(prepared) - 1
    )

    logging.info(
        "PERMANENT CHANNEL: ENABLED"
    )

    logging.info(
        "TOTAL CHANNELS: %s",
        channel_count
    )

    logging.info(
        "UPDATED: %s",
        updated
    )

    logging.info(
        "OUTPUT: %s",
        OUTPUT_FILE
    )

    logging.info(
        "UPDATE SUCCESSFUL"
    )

    logging.info(
        "======================================"
    )


# =====================================================
# MAIN
# =====================================================

def main():

    logging.info(
        "Starting %s V%s",
        BOT_NAME,
        VERSION
    )

    content = download_playlist()

    entries = parse_m3u(content)

    selected = find_sports_channels(
        entries
    )

    if not selected:

        raise RuntimeError(
            "No requested sports channels found. "
            "Existing playlist preserved."
        )

    working = check_all_channels(
        selected
    )

    # Permanent channel is added independently.
    # Therefore it remains even if no other stream works.

    generate_playlist(
        working
    )


# =====================================================
# START
# =====================================================

if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        logging.exception(
            "UPDATE FAILED: %s",
            error
        )

        sys.exit(1)
