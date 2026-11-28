"""
Valorant Live Score → SteelSeries OLED Proof of Concept
=======================================================

This is a simple proof-of-concept script that displays the current
Valorant round score on a SteelSeries OLED keyboard (screened-128x40).

How it works:
- Uses the official SteelSeries GameSense local API
- Reads the local Valorant client (read-only, via lockfile + presence)
- Pushes the live round score to the OLED
- Fully local — no external servers, no memory reading, no injection

This script was written with assistance from Grok AI (xAI) for transparency.
It is intended as a demonstration of what native Valorant support in
SteelSeries GG / GameSense could look like.

Requirements:
- SteelSeries GG running
- Valorant running
- Python 3.8+
- pip install requests

Usage:
    python valorant_oled_poc.py
"""

import base64
import json
import os
import time
import requests
from pathlib import Path
from urllib3.exceptions import InsecureRequestWarning

requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

# ---------- GameSense Configuration ----------
GAME_NAME = "VALORANT_LIVE_POC"
EVENT_NAME = "LIVE_SCORE"
DEVICE_TYPE = "screened-128x40"
ZONE = "one"

CORE_PROPS_PATHS = [
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SteelSeries" / "GG" / "coreProps.json",
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SteelSeries" / "SteelSeries Engine 3" / "coreProps.json",
]

def find_gamesense():
    """Locate the local GameSense API address."""
    for path in CORE_PROPS_PATHS:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if addr := data.get("address"):
                    return f"http://{addr}"
            except Exception:
                continue
    raise RuntimeError("SteelSeries GG is not running or coreProps.json not found")

def setup_oled(base_url):
    """Register the game and bind a simple two-line OLED handler."""
    requests.post(f"{base_url}/game_metadata", json={
        "game": GAME_NAME,
        "game_display_name": "Valorant Live Score (PoC)",
        "developer": "Community PoC (Grok AI assisted)"
    }, timeout=5)

    handler = {
        "game": GAME_NAME,
        "event": EVENT_NAME,
        "value_optional": True,
        "handlers": [{
            "device-type": DEVICE_TYPE,
            "zone": ZONE,
            "mode": "screen",
            "datas": [{
                "lines": [
                    {"has-text": True, "context-frame-key": "line1"},
                    {"has-text": True, "context-frame-key": "line2"},
                ]
            }]
        }]
    }
    requests.post(f"{base_url}/bind_game_event", json=handler, timeout=5).raise_for_status()

def push_oled(base_url, line1, line2):
    """Send text to the OLED."""
    requests.post(f"{base_url}/game_event", json={
        "game": GAME_NAME,
        "event": EVENT_NAME,
        "data": {"frame": {"line1": line1[:28], "line2": line2[:28]}}
    }, timeout=5)

# ---------- Valorant Local Client (read-only) ----------
LOCKFILE = Path(os.environ["LOCALAPPDATA"]) / "Riot Games" / "Riot Client" / "Config" / "lockfile"

def read_lockfile():
    if not LOCKFILE.exists():
        return None
    try:
        parts = LOCKFILE.read_text().strip().split(":")
        return {
            "name": parts[0],
            "pid": parts[1],
            "port": parts[2],
            "password": parts[3],
            "protocol": parts[4]
        }
    except Exception:
        return None

def get_puuid(lock):
    auth = base64.b64encode(f"riot:{lock['password']}".encode()).decode()
    url = f"https://127.0.0.1:{lock['port']}/chat/v1/session"
    r = requests.get(url, headers={"Authorization": f"Basic {auth}"}, verify=False, timeout=3)
    return r.json().get("puuid")

def get_presences(lock):
    auth = base64.b64encode(f"riot:{lock['password']}".encode()).decode()
    url = f"https://127.0.0.1:{lock['port']}/chat/v4/presences"
    r = requests.get(url, headers={"Authorization": f"Basic {auth}"}, verify=False, timeout=3)
    r.raise_for_status()
    return r.json().get("presences", [])

def parse_own_presence(presences, puuid):
    for p in presences:
        if p.get("puuid") == puuid and p.get("product") == "valorant" and p.get("private"):
            try:
                return json.loads(base64.b64decode(p["private"]))
            except Exception:
                continue
    return None

def main():
    print("Valorant OLED Proof of Concept (written with Grok AI)")
    print("-" * 55)

    gs_url = find_gamesense()
    print(f"GameSense found: {gs_url}")
    setup_oled(gs_url)
    print("OLED handler registered. Waiting for Valorant match...\n")

    last_lines = ("", "")
    last_push_time = 0
    DISPLAY_HOLD = 35  # Keep last score on screen for 35 seconds

    while True:
        try:
            lock = read_lockfile()
            if not lock:
                time.sleep(2)
                continue

            puuid = get_puuid(lock)
            if not puuid:
                time.sleep(2)
                continue

            private = parse_own_presence(get_presences(lock), puuid)

            line1, line2 = "Not in match", ""
            if private:
                state = private.get("sessionLoopState") or \
                        private.get("matchPresenceData", {}).get("sessionLoopState")
                if state == "INGAME":
                    ally = private.get("partyOwnerMatchScoreAllyTeam", "?")
                    enemy = private.get("partyOwnerMatchScoreEnemyTeam", "?")
                    line1 = f"Score {ally}-{enemy}"
                    line2 = "Valorant Live"
                else:
                    line1 = "In lobby / menu"
                    line2 = state or ""

            now = time.time()
            changed = (line1, line2) != last_lines
            should_refresh = (now - last_push_time) >= DISPLAY_HOLD

            if changed or should_refresh:
                push_oled(gs_url, line1, line2)
                print(f"OLED → {line1} | {line2}")
                last_lines = (line1, line2)
                last_push_time = now

        except Exception as e:
            print(f"Error: {e}")

        time.sleep(2)  # Check for score changes every 2 seconds

if __name__ == "__main__":
    main()
