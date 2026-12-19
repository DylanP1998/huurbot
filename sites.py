"""Huurbot: instellingen per site en vaste waarden."""

import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
import yaml
from bs4 import BeautifulSoup

BASE = Path(__file__).parent
CONFIG_FILE = BASE / "config.yaml"
STATE_FILE = BASE / "seen.json"
MAX_SEEN = 8000            # oudste meldingen vergeten zodra de lijst te lang wordt
MAX_DETAILS_PER_SITE = 15  # max aantal advertenties openen per site per run
SKIP_404_DAGEN = 7         # zoekpagina die niet bestaat: zo lang overslaan

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "nl-NL,nl;q=0.9,en;q=0.8",
}

# Per site: zoek-URL per plaats en hoe een link naar één woning eruitziet.
# "zoekplaatsen": site zoekt zelf al in de omgeving, dus een paar plaatsen is genoeg.
SITES = {
    "pararius": {
        "label": "Pararius",
        "url": "https://www.pararius.nl/huurwoningen/{plaats}/0-{max_huur}/{min_slaapkamers}-slaapkamers",
        "link": r"/(appartement|huis|studio|woning)-te-huur/[^/]+/[^/]+/[^/?#]+",
    },
    "huurwoningen": {
        "label": "Huurwoningen.nl",
        "url": "https://www.huurwoningen.nl/in/{plaats}/?price=0-{max_huur}&bedrooms={min_slaapkamers}",
        "link": r"/huren/[^/]+/[0-9a-f]{8}/[^/?#]+",
    },
    "funda": {
        "label": "Funda",
        "url": 'https://www.funda.nl/zoeken/huur?selected_area=["{plaats}"]'
               '&price="0-{max_huur}"&floor_area="{min_m2}-"&sort="date_down"',
        "link": r"/detail/huur/[^/]+/[^/]+/\d+",
    },
    "kamernet": {
        "label": "Kamernet",
        "url": "https://kamernet.nl/huren/huurwoningen-{plaats}",
        "link": r"/huren/(appartement|huis|studio)-[^/]+/[^/]+/[a-z]+-\d+",
        "zoekplaatsen": ["hillegom", "leiden", "haarlem", "hoofddorp", "noordwijk", "voorburg"],
    },
    "huurstunt": {
        "label": "Huurstunt",
        "url": "https://www.huurstunt.nl/huren/{plaats}/",
        "link": r"/(?!kamer/)[a-z-]+/huren/in/[^/]+/[^/]+/[A-Za-z0-9]+",
    },
    "directwonen": {
        "label": "DirectWonen",
        "url": "https://directwonen.nl/huurwoningen-huren/{plaats}",
        "link": r"/huurwoningen-huren/[^/]+/[^/]+/(?!kamer-)[a-z]+-\d+",
    },
    "123wonen": {
        "label": "123Wonen",
        "url": "https://www.123wonen.nl/huurwoningen/in/{plaats}",
        "link": r"/huur/[^/]+/[^/]+/[^/]+-\d+-\d+",
    },
    "ikwilhuren": {
        "label": "ikwilhuren.nu (MVGM)",
        "url": "https://ikwilhuren.nu/aanbod/{plaats}",
        "link": r"/object/[^/?#]+",
    },
}

