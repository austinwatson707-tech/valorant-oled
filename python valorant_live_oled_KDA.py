import base64
import json
import os
import time
import requests
from pathlib import Path
from urllib3.exceptions import InsecureRequestWarning
import re

requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

# ---------- GameSense ----------
GAME_NAME = "VALORANT_LIVE"
EVENT_NAME = "LIVE_STATS"
DEVICE_TYPE = "screened-128x40"
ZONE = "one"

CORE_PROPS_PATHS = [
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SteelSeries" / "GG" / "coreProps.json",
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SteelSeries" / "SteelSeries Engine 3" / "coreProps.json",
]

def find_gamesense():
    for path in CORE_PROPS_PATHS:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if addr := data.get("address"):
                    return f"http://{addr}"
            except Exception:
                pass
    raise RuntimeError("SteelSeries GG is not running")

def setup_oled(base_url):
    requests.post(f"{base_url}/game_metadata", json={
        "game": GAME_NAME, "game_display_name": "Valorant Live", "developer": "User"
    }, timeout=5)
    handler = {
        "game": GAME_NAME, "event": EVENT_NAME, "value_optional": True,
        "handlers": [{
            "device-type": DEVICE_TYPE, "zone": ZONE, "mode": "screen",
            "datas": [{"lines": [
                {"has-text": True, "context-frame-key": "line1"},
                {"has-text": True, "context-frame-key": "line2"},
            ]}]
        }]
    }
    requests.post(f"{base_url}/bind_game_event", json=handler, timeout=5).raise_for_status()

def push_oled(base_url, line1, line2):
    requests.post(f"{base_url}/game_event", json={
        "game": GAME_NAME, "event": EVENT_NAME,
        "data": {"frame": {"line1": line1[:28], "line2": line2[:28]}}
    }, timeout=5)

# ---------- Valorant ----------
LOCKFILE = Path(os.environ["LOCALAPPDATA"]) / "Riot Games" / "Riot Client" / "Config" / "lockfile"
LOG_PATH = Path(os.environ["LOCALAPPDATA"]) / "VALORANT" / "Saved" / "Logs" / "ShooterGame.log"

def read_lockfile():
    if not LOCKFILE.exists():
        return None
    try:
        parts = LOCKFILE.read_text().strip().split(":")
        return {"name": parts[0], "pid": parts[1], "port": parts[2], "password": parts[3], "protocol": parts[4]}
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
                pass
    return None

class LogTracker:
    def __init__(self):
        self.kills = 0
        self.deaths = 0
        self.assists = 0
        self.offset = 0

    def update(self):
        if not LOG_PATH.exists():
            return
        try:
            with open(LOG_PATH, "r", encoding="utf-8", errors="ignore") as f:
                f.seek(self.offset)
                lines = f.readlines()
                self.offset = f.tell()

            for line in lines:
                lower = line.lower()
                # Common voice / event patterns (still approximate)
                if any(x in lower for x in ["you killed", "enemy eliminated", "got a kill"]):
                    self.kills += 1
                if any(x in lower for x in ["you were killed", "you died", "eliminated by"]):
                    self.deaths += 1
                if "assist" in lower and "you" in lower:
                    self.assists += 1
        except Exception:
            pass

    def reset(self):
        self.kills = self.deaths = self.assists = 0

def main():
    gs_url = find_gamesense()
    print(f"GameSense: {gs_url}")
    setup_oled(gs_url)
    print("OLED ready (log-based K/D — approximate)")

    tracker = LogTracker()
    last_lines = ("", "")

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
                state = private.get("sessionLoopState") or private.get("matchPresenceData", {}).get("sessionLoopState")
                if state == "INGAME":
                    ally = private.get("partyOwnerMatchScoreAllyTeam", "?")
                    enemy = private.get("partyOwnerMatchScoreEnemyTeam", "?")
                    tracker.update()
                    line1 = f"Score {ally}-{enemy}"
                    line2 = f"K/D/A {tracker.kills}/{tracker.deaths}/{tracker.assists}"
                else:
                    if tracker.kills or tracker.deaths:
                        tracker.reset()
                    line1 = "In lobby"
                    line2 = state or ""

            if (line1, line2) != last_lines:
                push_oled(gs_url, line1, line2)
                print(f"OLED: {line1} | {line2}")
                last_lines = (line1, line2)
        except Exception as e:
            print("Error:", e)
        time.sleep(2)

if __name__ == "__main__":
    main()
