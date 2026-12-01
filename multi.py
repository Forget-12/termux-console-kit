#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import sys
import json
import time
import random
import hashlib
import threading
import select
import asyncio
from datetime import datetime, timezone

try:
    import termios
    import tty
except ImportError:
    termios = None
    tty = None

try:
    from curl_cffi import requests as cffi
except ImportError:
    print("ERROR: curl_cffi belum terpasang")
    sys.exit(1)

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.live import Live
from rich.layout import Layout
from rich import box

import bot

console = Console()
DIR = os.path.dirname(os.path.abspath(__file__))
EMAIL_FILE = os.path.join(DIR, "email.txt")
PROXY_FILE = os.path.join(DIR, "proxy.txt")
FP_DIR = os.path.join(DIR, "fingerprints")
TARGET = "https://faucetra.com"
DASH = TARGET + "/dashboard"
REFERRAL_CODE = "LP5N6B"
REFERRAL_URL = TARGET + "/ref/" + REFERRAL_CODE
SUPPORTED = ("gmail.com", "yahoo.com", "protonmail.com", "icloud.com", "ymail.com", "proton.me")
IMPERSONATE = [
    "chrome99", "chrome100", "chrome101", "chrome104", "chrome107",
    "chrome110", "chrome116", "chrome119", "chrome120", "chrome123",
    "chrome124", "chrome131", "chrome133a", "chrome136", "chrome142",
    "chrome145", "chrome146", "chrome150", "chrome99_android", "chrome131_android",
]
DEVICES = [
    "Pixel 6", "Pixel 6 Pro", "Pixel 6a", "Pixel 7", "Pixel 7 Pro", "Pixel 7a",
    "Pixel 8", "Pixel 8 Pro", "Pixel 8a", "Pixel 9", "Pixel 9 Pro", "Pixel 9a",
    "SM-S901B", "SM-S906B", "SM-S908B", "SM-S911B", "SM-S916B", "SM-S918B",
    "SM-S921B", "SM-S926B", "SM-S928B", "SM-G991B", "SM-G996B", "SM-G998B",
    "SM-A515F", "SM-A536B", "SM-A546B", "SM-A715F", "M2101K6G", "M2101K7AG",
    "M2012K11AG", "2201123G", "2201117TG", "22101316G", "2211133G",
    "23013RK75C", "23021RAAEG", "LE2121", "LE2123", "LE2115", "LE2101",
    "CPH2451", "CPH2449", "CPH2477", "CPH2493", "V2109", "V2111", "V2130",
]
ANDROID = ["10", "11", "12", "13", "14"]
CHROME = [str(v) for v in range(100, 150)]
UA_POOL = [
    (f"Mozilla/5.0 (Linux; Android {av}; {dev} Build/TQ3A.230901.001) "
     f"AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{cv}.0.0.0 Mobile Safari/537.36", dev, av, cv)
    for dev in DEVICES for av in ANDROID for cv in CHROME
]
debug_logs = []
_log_lock = threading.Lock()
_proxy_lock = threading.Lock()
_proxy_ok = {}
_fp_lock = threading.Lock()


def dlog(level, pesan):
    with _log_lock:
        debug_logs.append((datetime.now().strftime("%H:%M:%S"), level, str(pesan)[:180]))
        if len(debug_logs) > 120:
            del debug_logs[:-120]


def load_credentials():
    out = []
    if not os.path.exists(EMAIL_FILE):
        return out
    with open(EMAIL_FILE, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            email, password = line.split(":", 1)
            email = email.strip()
            if email.split("@")[-1].lower() in SUPPORTED:
                out.append((email, password.strip()))
    return out


def load_proxies():
    out = []
    if not os.path.exists(PROXY_FILE):
        return out
    with open(PROXY_FILE, encoding="utf-8", errors="ignore") as f:
        for line in f:
            p = line.strip()
            if p and not p.startswith("#"):
                out.append(p if "://" in p else "http://" + p)
    return out


def fp_path(email):
    return os.path.join(FP_DIR, re.sub(r"[^a-zA-Z0-9_.-]", "_", email.split("@")[0]) + ".json")


def get_fingerprint(email):
    path = fp_path(email)
    with _fp_lock:
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        seed = int(hashlib.sha256(email.lower().encode()).hexdigest(), 16)
        ua, dev, av, cv = UA_POOL[seed % len(UA_POOL)]
        fp = {
            "email": email,
            "user_agent": ua,
            "device": dev,
            "android": av,
            "chrome": cv,
            "impersonate": "chrome131_android" if int(cv) >= 120 else "chrome99_android",
            "sec_ch_ua": f'"Not)A;Brand";v="8", "Chromium";v="{cv}", "Android WebView";v="{cv}"',
            "sec_ch_ua_mobile": "?1",
            "sec_ch_ua_platform": '"Android"',
            "accept_language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        try:
            os.makedirs(FP_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(fp, f, indent=2, ensure_ascii=False)
        except Exception:
            pass
        return fp


def make_session(fp, proxy):
    s = cffi.Session(impersonate=fp["impersonate"])
    s.headers.update({
        "User-Agent": fp["user_agent"],
        "Accept-Language": fp["accept_language"],
        "sec-ch-ua": fp["sec_ch_ua"],
        "sec-ch-ua-mobile": fp["sec_ch_ua_mobile"],
        "sec-ch-ua-platform": fp["sec_ch_ua_platform"],
        "Origin": TARGET,
        "Referer": TARGET + "/",
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "*/*",
    })
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    return s


def proxy_ready(proxy, attempts=10):
    with _proxy_lock:
        if _proxy_ok.get(proxy):
            return True
    last = ""
    for i in range(1, attempts + 1):
        try:
            s = cffi.Session(impersonate="chrome131_android", timeout=25)
            s.proxies = {"http": proxy, "https": proxy}
            r = s.get(TARGET + "/", timeout=25)
            if r.status_code == 200 and "faucetra" in r.text.lower():
                with _proxy_lock:
                    _proxy_ok[proxy] = True
                return True
            last = f"HTTP {r.status_code}"
        except Exception as e:
            last = str(e)[:70]
        dlog("WARNING", f"proxy retry {i}/{attempts} {proxy.split('@')[-1]} {last}")
        time.sleep(min(3 * i, 12))
    return False


class Akun:
    def __init__(self, index, cred, proxy, fp):
        self.index = index
        self.email = cred[0]
        self.password = cred[1]
        self.proxy = proxy
        self.fp = fp
        self.saldo = 0.0
        self.success_count = 0
        self.error_count = 0
        self.status = "Menunggu"
        self.cooldown = None
        self.ip_address = proxy.split("@")[-1] if proxy else "-"
        self.running = False
        self.task = None

    def status_column(self, frame):
        spinner = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"][frame % 10]
        if self.error_count and self.status == "Error":
            return "[bold red]✗ Error[/bold red]"
        if self.success_count and self.status == "Selesai":
            cd = f"⏱ {self.cooldown}m" if self.cooldown else "✓ Siap"
            return f"[bold green]✓ {cd}[/bold green]"
        return f"[bold #00d9ff]{spinner} {self.status}[/bold #00d9ff]"


class SimpleUI:
    PAGE_SIZE = 50
    REFRESH = 1.0

    def __init__(self, accounts):
        self.accounts = accounts
        self.frame = 0
        self.tab = "main"
        self.page = 0
        self.quit = False

    def pages(self):
        return max(1, (len(self.accounts) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)

    def visible(self):
        self.page = max(0, min(self.page, self.pages() - 1))
        a = self.page * self.PAGE_SIZE
        return self.accounts[a:a + self.PAGE_SIZE]

    def read_key(self):
        try:
            if not select.select([sys.stdin], [], [], 0)[0]:
                return None
            ch = sys.stdin.read(1)
            if ch == "\x1b":
                extra = ""
                while len(extra) < 3:
                    if select.select([sys.stdin], [], [], 0.01)[0]:
                        extra += sys.stdin.read(1)
                    else:
                        break
                return {"[D": "left", "[C": "right", "[A": "up", "[B": "down"}.get(extra, "esc")
            return ch
        except Exception:
            return None

    def banner(self):
        now = datetime.now().strftime("%H:%M:%S")
        markup = (
            f"[bold #4ade80]◆[/bold #4ade80]  "
            f"[bold #00d9ff]FAUCETRA MULTI-AKUN[/bold #00d9ff]  "
            f"[dim #7fdbca]•[/dim #7fdbca]  "
            f"[bold #a78bfa]Forget Edition[/bold #a78bfa]  "
            f"[dim #7fdbca]•[/dim #7fdbca]  "
            f"[bold #facc15]⏱ {now}[/bold #facc15]  "
            f"[bold #4ade80]◆[/bold #4ade80]"
        )
        return Panel(Text.from_markup(markup), border_style="#4ade80", style="on #0d1b2a", height=3, padding=(0, 1))

    def total_panel(self):
        bal = sum(a.saldo for a in self.accounts)
        sukses = sum(a.success_count for a in self.accounts)
        err = sum(a.error_count for a in self.accounts)
        markup = (
            f"[bold #4ade80]💰 SALDO[/bold #4ade80] [bold #facc15]{bal:.8f}[/bold #facc15] DOGE"
            f"   [dim #7fdbca]│[/dim #7fdbca]   [bold #00d9ff]👥 {len(self.accounts)} Akun[/bold #00d9ff]"
            f"   [dim #7fdbca]│[/dim #7fdbca]   [bold #4ade80]✅ {sukses} Sukses[/bold #4ade80]"
            f"   [dim #7fdbca]│[/dim #7fdbca]   [bold #ef4444]❌ {err} Error[/bold #ef4444]"
        )
        return Panel(Text.from_markup(markup), border_style="#4ade80", style="on #0d2818", height=3, padding=(0, 1))

    def tabs(self):
        if self.tab == "main":
            base = "  [bold #00d9ff]▎ 📊 Dashboard[/bold #00d9ff]   [dim #7fdbca]🌐 IP[/dim #7fdbca]"
        else:
            base = "  [dim #7fdbca]📊 Dashboard[/dim #7fdbca]   [bold #00d9ff]▎ 🌐 IP[/bold #00d9ff]"
        if self.pages() > 1:
            base += "   [dim #7fdbca]│[/dim #7fdbca]   Tabs: "
            for p in range(self.pages()):
                base += f"[bold #facc15][{p+1}][/bold #facc15] " if p == self.page else f"[dim #7fdbca]{p+1}[/dim #7fdbca] "
        return Text.from_markup(base)

    def main_table(self):
        t = Table(show_header=True, header_style="bold #00d9ff on #0d2818", border_style="#4ade80", expand=True, padding=(0, 1))
        t.add_column("User", width=20, no_wrap=True)
        t.add_column("Saldo", width=14, no_wrap=True)
        t.add_column("S", width=7, no_wrap=True)
        t.add_column("E", width=7, no_wrap=True)
        t.add_column("Status Progress", width=22, no_wrap=True)
        for a in self.visible():
            t.add_row(a.email, f"{a.saldo:.8f}", str(a.success_count), str(a.error_count), a.status_column(self.frame))
        return t

    def ip_table(self):
        t = Table(show_header=True, header_style="bold #00d9ff on #0d2818", border_style="#4ade80", expand=True, padding=(0, 1))
        t.add_column("User", width=20, no_wrap=True)
        t.add_column("Endpoint / IP", width=44, no_wrap=False)
        for a in self.visible():
            t.add_row(a.email, a.ip_address or "Checking...")
        return t

    def log_panel(self):
        t = Table(show_header=True, header_style="bold yellow on #1e1e1e", border_style="yellow", expand=True, padding=(0, 1), box=None)
        t.add_column("Waktu", width=10, no_wrap=True)
        t.add_column("Level", width=10, no_wrap=True)
        t.add_column("Pesan Log Debug", ratio=1)
        if not debug_logs:
            t.add_row("--:--:--", "INFO", "Menunggu aktivitas proses...")
        else:
            for ts, lvl, msg in list(debug_logs)[-8:]:
                style = "bold green" if lvl == "SUCCESS" else ("bold red" if lvl == "ERROR" else ("bold yellow" if lvl == "WARNING" else "cyan"))
                t.add_row(ts, f"[{style}]{lvl}[/{style}]", msg)
        return Panel(t, title="[bold yellow]📋 LOG DEBUG REAL-TIME[/bold yellow]", border_style="yellow", style="on #0d1b2a", height=9)

    def footer(self):
        hint = "   [dim #7fdbca]←/→[/dim #7fdbca] Ganti Tab" if self.pages() > 1 else ""
        return Text.from_markup("[dim #7fdbca]t[/dim #7fdbca] Toggle View" + hint + "   [dim #7fdbca]q[/dim #7fdbca] Quit")

    def layout(self):
        l = Layout()
        l.split_column(
            Layout(name="banner", size=3),
            Layout(name="total", size=3),
            Layout(name="tabs", size=1),
            Layout(name="body", ratio=1),
            Layout(name="log", size=9),
            Layout(name="footer", size=1),
        )
        l["banner"].update(self.banner())
        l["total"].update(self.total_panel())
        l["tabs"].update(self.tabs())
        l["body"].update(self.main_table() if self.tab == "main" else self.ip_table())
        l["log"].update(self.log_panel())
        l["footer"].update(self.footer())
        return l

    def handle_key(self, key):
        if key == "q":
            self.quit = True
        elif key == "t":
            self.tab = "ip" if self.tab == "main" else "main"
        elif key in ("left", "h"):
            self.page = max(0, self.page - 1)
        elif key in ("right", "l"):
            self.page = min(self.pages() - 1, self.page + 1)
        elif key and key.isdigit() and 1 <= int(key) <= self.pages():
            self.page = int(key) - 1

    async def run(self):
        old = None
        can_cbreak = False
        try:
            if sys.stdin.isatty() and termios:
                old = termios.tcgetattr(sys.stdin)
                tty.setcbreak(sys.stdin.fileno())
                can_cbreak = True
        except Exception:
            pass
        try:
            with Live(self.layout(), refresh_per_second=1, screen=True, transient=False) as live:
                last = 0.0
                while not self.quit:
                    if can_cbreak:
                        try:
                            key = self.read_key()
                            if key:
                                self.handle_key(key)
                        except Exception:
                            pass
                    now = time.monotonic()
                    if now - last >= self.REFRESH:
                        last = now
                        self.frame += 1
                        live.update(self.layout())
                    await asyncio.sleep(0.05)
        finally:
            if can_cbreak and old is not None:
                try:
                    termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old)
                except Exception:
                    pass


def proses(akun):
    a = akun
    a.running = True
    try:
        a.status = "Proxy"
        if not proxy_ready(a.proxy):
            raise RuntimeError("proxy gagal konek")
        s = make_session(a.fp, a.proxy)

        a.status = "Referral"
        try:
            rr = s.get(REFERRAL_URL, timeout=25)
            dlog("INFO", f"{a.email} ref {REFERRAL_CODE} HTTP {rr.status_code}")
        except Exception as e:
            dlog("WARNING", f"{a.email} ref error {str(e)[:60]}")

        a.status = "Login"
        csrf = bot.get_csrf(s)
        bot.solve_iconcaptcha(s)
        bot.login(s, a.email, csrf)
        csrf = bot.get_csrf(s)

        a.status = "Saldo"
        saldo = bot.get_main_balance(s)
        a.saldo = saldo
        dlog("INFO", f"{a.email} saldo {saldo:.8f}")
        if saldo > 0:
            a.status = "Withdraw"
            bot.auto_withdraw(s, csrf)
            a.saldo = bot.get_main_balance(s)

        a.status = "Klaim"
        sukses = False
        try:
            sukses = bot.claim(s, csrf)
        except Exception as e:
            dlog("ERROR", f"{a.email} claim {str(e)[:90]}")
        if sukses:
            a.success_count += 1
            a.status = "Withdraw"
            bot.auto_withdraw(s, csrf)
            a.saldo = bot.get_main_balance(s)
        else:
            a.error_count += 1

        a.status = "Cooldown"
        a.cooldown = bot.parse_cooldown(s)
        a.status = "Selesai"
        dlog("SUCCESS" if sukses else "WARNING", f"{a.email} selesai claim={sukses} cd={a.cooldown}")
    except Exception as e:
        a.error_count += 1
        a.status = "Error"
        dlog("ERROR", f"{a.email} {str(e)[:100]}")
    finally:
        a.running = False


def main():
    creds = load_credentials()
    proxies = load_proxies()
    if not creds:
        console.print("[bold red]Tidak ada akun.[/bold red]")
        return 1
    if not proxies:
        console.print("[bold red]proxy.txt kosong.[/bold red]")
        return 1

    accounts = [
        Akun(i + 1, cred, proxies[i % len(proxies)], get_fingerprint(cred[0]))
        for i, cred in enumerate(creds)
    ]
    dlog("INFO", f"{len(accounts)} akun · {len(proxies)} proxy · {len(UA_POOL)} UA")

    async def runner():
        loop = asyncio.get_running_loop()
        tasks = []
        sem = asyncio.Semaphore(8)

        async def job(acc):
            async with sem:
                await loop.run_in_executor(None, proses, acc)

        for acc in accounts:
            tasks.append(asyncio.create_task(job(acc)))
        ui = SimpleUI(accounts)
        try:
            await ui.run()
        finally:
            for t in tasks:
                t.cancel()

    try:
        asyncio.run(runner())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
