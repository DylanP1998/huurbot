"""
Huurbot: loopt huursites af en stuurt een Telegram-bericht bij nieuw aanbod
dat aan je wensen voldoet.

Werking per run:
  1. Haalt per site en per plaats de zoekpagina op (sites tegelijk, per site rustig na elkaar).
  2. Zoekt de links naar losse woningen en leest prijs, m² en kamers uit.
  3. Filtert op plaats, prijs, m², slaapkamers en status (verhuurd/gereserveerd).
  4. Opent elke nieuwe woning en controleert je wensen (bijv. balkon of tuin).
  5. Stuurt passende woningen naar Telegram en onthoudt alles in seen.json.

Bij de allereerste run wordt alleen het huidige aanbod opgeslagen,
zodat je niet tientallen oude woningen tegelijk binnenkrijgt.
"""

import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests
import yaml

from sites import *  # noqa: F401,F403
from melden import *  # noqa: F401,F403
from lezen import *  # noqa: F401,F403
from zoeken import doorzoek_site


# ---------- hoofdprogramma ----------

def bericht(item):
    plaats = item["plaats"].replace("-", " ").title()
    regels = [f"🏠 <b>Nieuw in {esc(plaats)}</b>"]
    if item["titel"]:
        regels.append(esc(item["titel"]))
    details = []
    if item["prijs"]:
        details.append(f"€{item['prijs']:,} p/m".replace(",", "."))
    if item["m2"]:
        details.append(f"{item['m2']} m²")
    if item["slpk"]:
        details.append(f"{item['slpk']} slpk")
    elif item["kamers"]:
        details.append(f"{item['kamers']} kamers")
    if details:
        regels.append(" · ".join(details))
    if item.get("onleesbaar"):
        regels.append("⚠️ Wensen niet gecontroleerd, check zelf")
    else:
        regels += [f"✓ {esc(r)}" for r in item.get("redenen", [])]
    regels.append(f"via {esc(item['bron'])}")
    regels.append(item["url"])
    return "\n".join(regels)


def main():
    laad_env()
    log = BASE / "log.txt"   # logbestand op de Mac klein houden
    if log.exists() and log.stat().st_size > 2_000_000:
        log.write_text("", encoding="utf-8")
    cfg = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    state = load_state()
    first_run = not state["seen"]
    seen = set(state["seen"])
    keys = set(state["keys"])
    drempel = cfg.get("waarschuw_na_fouten", 6)

    actief = [s for s, aan in cfg.get("sites", {}).items() if aan and s in SITES]
    with ThreadPoolExecutor(max_workers=len(actief) or 1) as pool:
        resultaten = dict(zip(actief, pool.map(
            lambda s: doorzoek_site(s, cfg, seen, state["niet_gevonden"], first_run), actief)))

    nieuw, totaal, waarschuwingen = [], 0, []
    for site_id, res in resultaten.items():
        totaal += res["totaal"]
        for bron in res["ok"]:
            state["fouten"][bron] = 0
            if bron in state["gewaarschuwd"]:
                state["gewaarschuwd"].remove(bron)
        for bron in res["404"]:
            state["niet_gevonden"][bron] = time.time()
            print(f"{bron}: pagina bestaat niet, {SKIP_404_DAGEN} dagen overslaan")
        for bron, fout in res["fouten"].items():
            n = state["fouten"].get(bron, 0) + 1
            state["fouten"][bron] = n
            print(f"{bron}: FOUT ({fout}), {n}x achter elkaar")
            if n >= drempel and bron not in state["gewaarschuwd"]:
                waarschuwingen.append(f"• {esc(bron)}: {esc(fout)[:100]}")
                state["gewaarschuwd"].append(bron)

        for item in res["afgewezen"]:
            seen.add(item["url"])
            state["seen"].append(item["url"])
        for item in res["kandidaten"]:
            if item["url"] in seen:
                continue
            seen.add(item["url"])
            state["seen"].append(item["url"])
            key = f"{item['plaats']}|{item['prijs']}|{item['m2']}"
            if item["prijs"] and item["m2"]:
                if key in keys:      # zelfde woning al via andere site gemeld
                    continue
                keys.add(key)
                state["keys"].append(key)
            nieuw.append(item)

    if first_run:
        telegram(f"✅ Huurbot staat aan. {len(nieuw)} woningen in het huidige aanbod opgeslagen; "
                 f"vanaf nu krijg je alleen nieuwe woningen die aan je wensen voldoen.")
    else:
        for item in nieuw:
            telegram(bericht(item))
    if waarschuwingen:
        telegram("⚠️ Huurbot: deze zoekpagina's werken al een tijdje niet:\n" + "\n".join(waarschuwingen)
                 + "\nMisschien blokkeert de site de bot of is de site veranderd.")

    save_state(state)
    print(f"Klaar: {len(nieuw)} {'opgeslagen (eerste run)' if first_run else 'gemeld'}.")


if __name__ == "__main__":
    sys.exit(main())
