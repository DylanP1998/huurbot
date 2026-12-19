"""Huurbot: één site doorzoeken."""

import re
import time

import requests

from sites import *  # noqa: F401,F403
from lezen import *  # noqa: F401,F403


# ---------- per site ----------

def doorzoek_site(site_id, cfg, seen, niet_gevonden, first_run):
    site = SITES[site_id]
    link_re = re.compile(site["link"])
    pauze = cfg.get("pauze_tussen_paginas", 2)
    plaatsen = cfg["plaatsen"]
    zoek = [p for p in site.get("zoekplaatsen", plaatsen) if p in plaatsen] or plaatsen
    res = {"kandidaten": [], "afgewezen": [], "fouten": {}, "ok": [], "404": [], "totaal": 0}

    for plaats in zoek:
        bron = f"{site['label']} {plaats}"
        if time.time() - niet_gevonden.get(bron, 0) < SKIP_404_DAGEN * 86400:
            continue
        url = site["url"].format(plaats=plaats, max_huur=cfg["max_huur"],
                                 min_slaapkamers=cfg["min_slaapkamers"], min_m2=cfg.get("min_m2", 0))
        try:
            items = parse_listings(fetch(url), url, link_re)
            res["ok"].append(bron)
        except requests.HTTPError as e:
            code = e.response.status_code if e.response is not None else None
            (res["404"].append(bron) if code in (404, 410) else res["fouten"].__setitem__(bron, str(e)))
            time.sleep(pauze)
            continue
        except Exception as e:  # noqa: BLE001
            res["fouten"][bron] = str(e)
            time.sleep(pauze)
            continue

        for item in items:
            item["plaats"] = plaats_in_url(item["url"], plaatsen)
            if not item["plaats"] or item["url"] in seen or not past_basis(item, cfg):
                continue
            res["totaal"] += 1
            item["bron"] = site["label"]
            if item["url"] not in {k["url"] for k in res["kandidaten"]}:
                res["kandidaten"].append(item)
        print(f"{bron}: {len(items)} links")
        time.sleep(pauze)

    if first_run:
        return res

    # Nieuwe woningen openen en wensen controleren
    gecheckt = []
    for item in res["kandidaten"][:MAX_DETAILS_PER_SITE]:
        try:
            tekst = advertentie_tekst(fetch(item["url"])) + " " + item["kaart"]
            ok, redenen = check_wensen(tekst, cfg)
            if item["m2"] is None:
                item["m2"] = getal(M2_RE, tekst)
                if item["m2"] and item["m2"] < cfg.get("min_m2", 0):
                    ok, redenen = False, ["te klein"]
            item["onleesbaar"] = False
        except Exception as e:  # noqa: BLE001
            ok, redenen = cfg.get("onleesbaar_toch_melden", True), [f"advertentie niet te openen ({e})"]
            item["onleesbaar"] = True
        item["redenen"] = redenen
        (gecheckt if ok else res["afgewezen"]).append(item)
        print(f"  {'✓' if ok else '✗'} {item['url']} {redenen}")
        time.sleep(pauze)
    # Wat niet geopend is, blijft staan voor de volgende run
    res["kandidaten"] = gecheckt
    return res
