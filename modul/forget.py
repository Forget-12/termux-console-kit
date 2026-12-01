import os
import sys
import json
import time
import requests

DIR = os.path.dirname(os.path.abspath(__file__))
API_FILE = os.path.join(DIR, "api.json")


def load_api():
    try:
        with open(API_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        raise RuntimeError("gagal baca modul/api.json: " + str(e))


def solve(page_url=None, sitekey=None, status=None):
    cfg = load_api()
    url = page_url or cfg["page_url"]
    sk = sitekey or cfg["sitekey"]
    endpoint = cfg["solver_url"]
    last = ""
    for attempt in range(1, int(cfg.get("max_attempts", 5)) + 1):
        try:
            r = requests.post(
                endpoint,
                json={"url": url, "sitekey": sk},
                timeout=(cfg.get("timeout_connect", 10), cfg.get("timeout_read", 180)),
                proxies={"http": None, "https": None},
            )
        except Exception as e:
            last = str(e)
            if status:
                status("SOLVER", "retry " + str(attempt) + ": " + last[:60])
            time.sleep(cfg.get("backoff_base", 5) * attempt)
            continue
        if r.status_code != 200:
            last = "HTTP " + str(r.status_code)
            time.sleep(cfg.get("backoff_base", 5) * attempt)
            continue
        try:
            token = r.json().get("token") or ""
        except Exception:
            last = "JSON buruk"
            time.sleep(cfg.get("backoff_base", 5))
            continue
        if len(token) >= int(cfg.get("min_token_length", 100)):
            if status:
                status("SOLVER", "token diterima (" + str(len(token)) + " char)")
            return token
        last = "token pendek " + str(len(token))
        time.sleep(cfg.get("backoff_base", 5))
    raise RuntimeError("solver gagal: " + str(last))
