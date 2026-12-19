"""Huurbot: opslag en meldingen (Telegram, Mac)."""

from sites import *  # noqa: F401,F403

# ---------- opslag ----------

def load_state():
    state = {"seen": [], "keys": [], "fouten": {}, "gewaarschuwd": [], "niet_gevonden": {}}
    if STATE_FILE.exists():
        state.update(json.loads(STATE_FILE.read_text(encoding="utf-8")))
    return state


def save_state(state):
    state["seen"] = state["seen"][-MAX_SEEN:]
    state["keys"] = state["keys"][-MAX_SEEN:]
    STATE_FILE.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------- Telegram ----------

def laad_env():
    """Leest TELEGRAM_TOKEN en TELEGRAM_CHAT_ID uit .env (voor gebruik op de Mac)."""
    env = BASE / ".env"
    if env.exists():
        for regel in env.read_text(encoding="utf-8").splitlines():
            if "=" in regel and not regel.strip().startswith("#"):
                k, v = regel.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def mac_melding(text):
    """Melding rechtsboven op de Mac (alleen als de bot op een Mac draait)."""
    if sys.platform != "darwin":
        return
    schoon = re.sub(r"<[^>]+>", "", text).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    regels = [r for r in schoon.splitlines() if r.strip()]
    titel, rest = regels[0] if regels else "Huurbot", " · ".join(regels[1:3])
    q = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    import subprocess
    subprocess.run(["osascript", "-e", f'display notification "{q(rest)}" with title "{q(titel)}" '
                    f'sound name "Glass"'], check=False)


def telegram(text):
    mac_melding(text)
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_ids = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_ids:
        print("[geen Telegram ingesteld]\n" + text + "\n")
        return
    for chat_id in [c.strip() for c in chat_ids.split(",") if c.strip()]:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
                timeout=20,
            )
            if not r.ok:
                print(f"Telegram-fout voor {chat_id}: {r.status_code} {r.text}")
        except requests.RequestException as e:
            print(f"Telegram-fout voor {chat_id}: {e}")
        time.sleep(0.5)


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
