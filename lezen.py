"""Huurbot: pagina's uitlezen en wensen controleren."""

from sites import *  # noqa: F401,F403

PRICE_RE = re.compile(r"€\s?([\d\.]{3,7})")
M2_RE = re.compile(r"(\d{2,3})\s?(?:m²|m2|m\^2)", re.I)
SLPK_RE = re.compile(r"(\d+)\s*(?:slaapkamers?|bedrooms?)", re.I)
KAMERS_RE = re.compile(r"(\d+)\s*(?:(?<!slaap)kamers?|rooms?)\b", re.I)
STATUS_RE = re.compile(r"\b(verhuurd|gereserveerd|onder optie|rented|under option)\b", re.I)
NEGATIE_RE = re.compile(r"\b(geen|no|zonder|without|niet)\s+(\w+\s+){0,2}$", re.I)
RUIS_RE = re.compile(r"similar|related|vergelijk|recommend|aanbevol|footer|cookie|nieuwste|newest", re.I)


# ---------- uitlezen ----------

def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.text


def normalize(url):
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/"), "", ""))


def plaats_in_url(url, plaatsen):
    path = urlsplit(url).path.lower()
    for p in plaatsen:
        if re.search(rf"(?<![a-z]){re.escape(p)}(?![a-z]|-lb)", path):
            return p
    return None


def kaart_tekst(a):
    """Tekst van de advertentiekaart rond een link: omhoog tot er een prijs in staat."""
    node, beste = a, a.get_text(" ", strip=True)
    for _ in range(7):
        t = " ".join(node.get_text(" ", strip=True).split())
        if len(t) > 1200:
            break
        beste = t
        if "€" in t:
            break
        if node.parent is None:
            break
        node = node.parent
    return beste


def getal(regex, tekst, punten=False):
    m = regex.search(tekst)
    if not m:
        return None
    try:
        return int(m.group(1).replace(".", "")) if punten else int(m.group(1))
    except ValueError:
        return None


def parse_listings(html, page_url, link_re):
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for a in soup.find_all("a", href=True):
        if not link_re.search(a["href"]):
            continue
        url = normalize(urljoin(page_url, a["href"]))
        kaart = kaart_tekst(a)
        titel = " ".join(a.get_text(" ", strip=True).split())
        item = found.setdefault(url, {"url": url, "titel": "", "kaart": "", "prijs": None,
                                      "m2": None, "slpk": None, "kamers": None})
        if len(titel) > len(item["titel"]) and len(titel) < 150:
            item["titel"] = titel
        if len(kaart) > len(item["kaart"]):
            item["kaart"] = kaart
        item["prijs"] = item["prijs"] or getal(PRICE_RE, kaart, punten=True)
        item["m2"] = item["m2"] or getal(M2_RE, kaart)
        item["slpk"] = item["slpk"] or getal(SLPK_RE, kaart)
        item["kamers"] = item["kamers"] or getal(KAMERS_RE, kaart)
    return list(found.values())


def past_basis(item, cfg):
    """Filters die al op de zoekpagina te zien zijn. Onbekend = doorlaten."""
    if STATUS_RE.search(item["kaart"]) or re.search(r"studio|/kamer", item["url"] + " " + item["titel"], re.I):
        return False
    if item["prijs"] and item["prijs"] > cfg["max_huur"]:
        return False
    if item["m2"] and item["m2"] < cfg.get("min_m2", 0):
        return False
    min_slpk = cfg.get("min_slaapkamers", 0)
    if item["slpk"] is not None and item["slpk"] < min_slpk:
        return False
    if item["slpk"] is None and item["kamers"] is not None and item["kamers"] < min_slpk + 1:
        return False
    return True


def advertentie_tekst(html):
    """Tekst van de advertentie zelf, zonder menu's, footer en 'vergelijkbare woningen'."""
    soup = BeautifulSoup(html, "html.parser")
    meta = " ".join(m.get("content", "") for m in soup.find_all("meta")
                    if m.get("name") == "description" or m.get("property") == "og:description")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside", "form"]):
        tag.decompose()
    for tag in soup.find_all(True):
        if tag.attrs is None:
            continue
        kenmerk = " ".join(tag.get("class", [])) + " " + (tag.get("id") or "")
        if RUIS_RE.search(kenmerk):
            tag.decompose()
    hoofd = soup.find("main") or soup.body or soup
    return meta + " " + " ".join(hoofd.get_text(" ", strip=True).split())


def heeft_woord(tekst, woorden):
    """Eerste woord dat voorkomt en niet ontkend wordt ('geen balkon')."""
    for w in woorden:
        for m in re.finditer(rf"(?<![\w]){re.escape(w)}(?![\w])", tekst, re.I):
            voor = tekst[max(0, m.start() - 30):m.start()]
            if not NEGATIE_RE.search(voor):
                return w
    return None


def heeft_zin(tekst, zinnen):
    for z in zinnen:
        patroon = r"\s+".join(re.escape(d) for d in z.split())
        if re.search(rf"(?<![\w]){patroon}(?![\w])" if z[-1].isalnum() else rf"(?<![\w]){patroon}",
                     tekst, re.I):
            return z
    return None


def check_wensen(tekst, cfg):
    """Geeft (ok, redenen) terug."""
    for regel in cfg.get("uitsluiten", []):
        z = heeft_zin(tekst, regel["zinnen"])
        if z:
            return False, [f"uitgesloten: {regel['naam']} ('{z}')"]
    gevonden = []
    for eis in cfg.get("moet_hebben", []):
        w = heeft_woord(tekst, eis["woorden"])
        if not w:
            return False, [f"mist: {eis['naam']}"]
        gevonden.append(f"{eis['naam']} ({w})")
    return True, gevonden
