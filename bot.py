#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import sys
import json
import time
import base64
import asyncio
import select
import requests
from datetime import datetime

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.live import Live
from rich.layout import Layout

try:
    import termios
    import tty
except ImportError:
    termios = None
    tty = None

BASE = "https://faucetra.com"
DASH_URL = BASE + "/dashboard"
CAPTCHA_HASH = "h4nm7x1q"
CAPTCHA_VAL_ID = "r9b4mz2k"

DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(DIR, "config")
EMAIL_FILE = os.path.join(CONFIG_DIR, "email.json")
UA_FILE = os.path.join(CONFIG_DIR, "user_agent.json")
COOKIE_FILE = os.path.join(DIR, "session_cookies.json")
CSRF_FILE = os.path.join(DIR, "csrf.txt")

sys.path.insert(0, os.path.join(DIR, "modul"))
import forget

UA_DEFAULT = ("Mozilla/5.0 (Linux; Android 13; 22120RN86N Build/TQ3A.230901.001) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.7204.63 Mobile Safari/537.36")


def load_config():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    email = ""
    if os.path.exists(EMAIL_FILE):
        try:
            with open(EMAIL_FILE, encoding="utf-8") as f:
                email = json.load(f).get("email", "").strip()
        except Exception:
            email = ""
    while not email or "@" not in email:
        try:
            email = input("[?] Masukkan email Faucetra: ").strip()
        except (KeyboardInterrupt, EOFError):
            raise SystemExit(0)
    with open(EMAIL_FILE, "w", encoding="utf-8") as f:
        json.dump({"email": email}, f, indent=2)

    ua = ""
    if os.path.exists(UA_FILE):
        try:
            with open(UA_FILE, encoding="utf-8") as f:
                ua = json.load(f).get("user_agent", "").strip()
        except Exception:
            ua = ""
    if not ua:
        ua = UA_DEFAULT
        with open(UA_FILE, "w", encoding="utf-8") as f:
            json.dump({"user_agent": ua}, f, indent=2)
    return email, ua


EMAIL, UA = load_config()

STATE = {
    "status": "Menunggu",
    "saldo": 0.0,
    "sukses": 0,
    "error": 0,
    "cooldown": None,
    "frame": 0,
    "detail": "",
    "quit": False,
}


def log(tag, msg):
    t = tag.upper()
    if t == "ERROR":
        STATE["status"] = "Error"
        STATE["error"] += 1
    elif t == "CLAIM" and "BERHASIL" in str(msg).upper():
        STATE["status"] = "Klaim Sukses"
        STATE["sukses"] += 1
    elif t == "WITHDRAW" and "BERHASIL" in str(msg).upper():
        STATE["status"] = "Withdraw Sukses"
    elif t == "COOLDOWN":
        STATE["status"] = "Cooldown"
        m = re.search(r"(\d+)", str(msg))
        STATE["cooldown"] = int(m.group(1)) if m else 0
    elif t == "SALDO":
        m = re.search(r"([\d]+\.[\d]+)", str(msg))
        if m:
            STATE["saldo"] = float(m.group(1))
    else:
        durum = {
            "CSRF": "CSRF", "CAPTCHA": "Captcha", "LOGIN": "Login",
            "SOLVER": "Solver Turnstile", "VERIFY": "Verifikasi",
            "SALDO_AWAL": "Cek Saldo", "BOT": "Menyiapkan",
        }
        STATE["status"] = durum.get(t, t)
    STATE["detail"] = str(msg)[:80]


def make_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept": "*/*",
        "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
        "Origin": BASE,
        "Referer": BASE + "/",
        "X-Requested-With": "XMLHttpRequest",
    })
    return s


def get_csrf(session):
    r = session.get(BASE + "/", timeout=25)
    r.raise_for_status()
    m = re.search(r"csrfToken\s*=\s*'([^']+)'", r.text)
    if not m:
        raise RuntimeError("csrfToken tidak ditemukan")
    return m.group(1)


def solve_iconcaptcha(session):
    session.get(BASE + "/captcha/i/light", timeout=25)
    r = session.post(
        f"{BASE}/captcha/int/{CAPTCHA_HASH}",
        json={"theme": "light"},
        timeout=25,
    )
    data = r.json()
    if data.get("success") != 200 or not data.get("url"):
        raise RuntimeError("gagal ambil tantangan: " + r.text[:120])

    svg = base64.b64decode(data["url"].split(",", 1)[1]).decode("utf-8", "ignore")
    grup = []
    for m in re.finditer(r'<g transform="translate\(([\d.]+) ([\d.]+)\)([^"]*)"', svg):
        awal = m.start()
        akhir = svg.find("</g>", awal)
        grup.append((float(m.group(1)), float(m.group(2)), "animateTransform" in svg[awal:akhir + 4]))

    target = [g for g in grup if not g[2]]
    if not target:
        raise RuntimeError("tidak ada ikon non-rotasi")
    x, y, _ = target[0]
    val = session.post(
        f"{BASE}/captcha/val/{CAPTCHA_VAL_ID}",
        data={"x": str(x + 19), "y": str(y + 16)},
        timeout=25,
    )
    try:
        j = val.json()
    except Exception:
        raise RuntimeError("validasi bukan JSON: " + val.text[:120])
    if j.get("success") != 200:
        raise RuntimeError("validasi gagal: " + str(j)[:120])
    log("CAPTCHA", f"oked target=({x},{y})")
    return True


def login(session, email, csrf):
    r = session.post(
        BASE + "/src/Helper/access.php",
        data={"csrfToken": csrf, "email": email},
        timeout=30,
    )
    try:
        j = r.json()
    except Exception:
        raise RuntimeError("login bukan JSON: " + r.text[:120])
    if str(j.get("status")) != "200":
        raise RuntimeError("login gagal: " + str(j.get("message") or j)[:160])
    log("LOGIN", "berhasil")
    try:
        with open(COOKIE_FILE, "w") as f:
            json.dump(session.cookies.get_dict(), f, indent=2)
        with open(CSRF_FILE, "w") as f:
            f.write(csrf)
    except Exception:
        pass
    return True


def solve_turnstile():
    return forget.solve(status=log)


def claim(session, csrf, max_retry=5):
    token = solve_turnstile()
    for attempt in range(1, max_retry + 1):
        r = session.post(
            BASE + "/src/Helper/turnstile.php",
            data={"csrfToken": csrf, "token": token},
            timeout=60,
        )
        try:
            j = r.json()
        except Exception:
            return False
        status = str(j.get("status"))
        pesan = re.sub(r"<[^>]+>", "", str(j.get("message") or ""))
        if status == "200":
            log("VERIFY", "turnstile oke")
            try:
                csrf_baru = get_csrf(session)
            except Exception:
                csrf_baru = csrf
            solve_iconcaptcha(session)
            rk = session.post(
                BASE + "/src/Helper/faucet.php",
                data={"csrfToken": csrf_baru},
                timeout=60,
            )
            try:
                jk = rk.json()
            except Exception:
                return False
            pk = re.sub(r"<[^>]+>", "", str(jk.get("message") or ""))
            if str(jk.get("status")) == "200":
                log("CLAIM", "BERHASIL " + pk[:80])
                return True
            log("CLAIM", f"faucet [{jk.get('status')}]: {pk[:100]}")
            return False
        if "temporarily blocked" in pesan.lower():
            time.sleep(30 * attempt)
            token = solve_turnstile()
            continue
        if "invalid turnstile" in pesan.lower():
            token = solve_turnstile()
            time.sleep(3)
            continue
        log("CLAIM", f"gagal [{status}]: {pesan[:100]}")
        return False
    return False


def get_main_balance(session):
    r = session.get(DASH_URL, timeout=25)
    m = re.search(r"DOGE Main Balance.{0,300}?([\d]+\.[\d]{8})", r.text, re.S)
    return float(m.group(1)) if m else 0.0


def auto_withdraw(session, csrf, minimum=0.00000001):
    saldo = get_main_balance(session)
    log("SALDO", f"DOGE tersedia = {saldo:.8f}")
    if saldo < minimum:
        return False
    try:
        solve_iconcaptcha(session)
        r = session.post(BASE + "/src/Helper/withdraw.php", data={"csrfToken": csrf}, timeout=60)
        j = r.json()
        pesan = re.sub(r"<[^>]+>", "", str(j.get("message") or ""))
        if str(j.get("status")) == "200":
            log("WITHDRAW", f"BERHASIL {saldo:.8f} DOGE {pesan[:60]}")
            return True
        log("WITHDRAW", f"gagal [{j.get('status')}]: {pesan[:100]}")
    except Exception as e:
        log("WITHDRAW", "error " + str(e)[:100])
    return False


def parse_cooldown(session):
    try:
        t = session.get(DASH_URL, timeout=25).text
        m = re.search(r'fa-clock[^>]*>\s*(?:</i>)?\s*(\d+)\s*Min', t)
        if not m:
            m = re.search(r'(\d+)\s*Min\s*</button>', t)
        if m:
            menit = int(m.group(1))
            log("COOLDOWN", f"{menit} menit lagi")
            return max(1, menit) + 1
        if re.search(r"Claim DOGE", t):
            log("COOLDOWN", "faucet siap")
            return 1
    except Exception as e:
        log("COOLDOWN", "gagal parse " + str(e)[:80])
    return 2


def cek_saldo(session):
    r = session.get(DASH_URL, timeout=25)
    t = r.text
    m = re.search(r"Total Earnings.{0,300}?([\d]+\.[\d]{8})", t, re.S)
    total = m.group(1) if m else "-"
    m2 = re.search(r"Today.{0,300}?([\d]+\.[\d]{8})", t, re.S)
    today = m2.group(1) if m2 else "-"
    log("SALDO", f"total={total} hari ini={today}")
    return total, today


class SimpleUI:
    def __init__(self):
        self.console = Console()

    def read_key(self):
        try:
            if not select.select([sys.stdin], [], [], 0)[0]:
                return None
            return sys.stdin.read(1)
        except Exception:
            return None

    def banner(self):
        now = datetime.now().strftime("%H:%M:%S")
        markup = (
            f"[bold #4ade80]◆[/bold #4ade80]  "
            f"[bold #00d9ff]FAUCETRA AUTO-CLAIM[/bold #00d9ff]  "
            f"[dim #7fdbca]•[/dim #7fdbca]  "
            f"[bold #a78bfa]Forget Edition[/bold #a78bfa]  "
            f"[dim #7fdbca]•[/dim #7fdbca]  "
            f"[bold #facc15]⏱ {now}[/bold #facc15]  "
            f"[bold #4ade80]◆[/bold #4ade80]"
        )
        return Panel(Text.from_markup(markup), border_style="#4ade80", style="on #0d1b2a", height=3, padding=(0, 1))

    def total(self):
        markup = (
            f"[bold #4ade80]💰 SALDO[/bold #4ade80] [bold #facc15]{STATE['saldo']:.8f}[/bold #facc15] DOGE"
            f"   [dim #7fdbca]│[/dim #7fdbca]   [bold #00d9ff]👥 {EMAIL}[/bold #00d9ff]"
            f"   [dim #7fdbca]│[/dim #7fdbca]   [bold #4ade80]✅ {STATE['sukses']} Sukses[/bold #4ade80]"
            f"   [dim #7fdbca]│[/dim #7fdbca]   [bold #ef4444]❌ {STATE['error']} Error[/bold #ef4444]"
        )
        return Panel(Text.from_markup(markup), border_style="#4ade80", style="on #0d2818", height=3, padding=(0, 1))

    def status_cell(self):
        frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        spin = frames[STATE["frame"] % 10]
        if STATE["status"] == "Error":
            return "[bold red]✗ Error[/bold red]"
        if "Sukses" in STATE["status"]:
            return f"[bold green]✓ {STATE['status']}[/bold green]"
        if STATE["status"] == "Cooldown":
            return f"[bold #facc15]⏱ {STATE['cooldown']} menit[/bold #facc15]"
        if STATE["status"] == "Menunggu Cooldown":
            return "[bold #facc15]⏳ Menunggu Cooldown[/bold #facc15]"
        return f"[bold #00d9ff]{spin} {STATE['status']}[/bold #00d9ff]"

    def body(self):
        t = Table(show_header=True, header_style="bold #00d9ff on #0d2818", border_style="#4ade80", expand=True, padding=(0, 1))
        t.add_column("User", width=30, no_wrap=True)
        t.add_column("Saldo", width=16, no_wrap=True)
        t.add_column("Status Progress", ratio=1)
        t.add_row(EMAIL, f"{STATE['saldo']:.8f}", self.status_cell())
        return Panel(t, title="[bold #00d9ff]AKUN / PROGRES[/bold #00d9ff]", border_style="#4ade80", style="on #0d1b2a")

    def footer(self):
        return Text.from_markup("[dim #7fdbca]q[/dim #7fdbca] Quit   [dim #7fdbca]detail:[/dim #7fdbca] " + STATE["detail"])

    def layout(self):
        l = Layout()
        l.split_column(
            Layout(name="banner", size=3),
            Layout(name="total", size=3),
            Layout(name="body", ratio=1),
            Layout(name="footer", size=1),
        )
        l["banner"].update(self.banner())
        l["total"].update(self.total())
        l["body"].update(self.body())
        l["footer"].update(self.footer())
        return l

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
            with Live(self.layout(), refresh_per_second=2, screen=True, transient=False) as live:
                last = 0.0
                while not STATE["quit"]:
                    if can_cbreak:
                        try:
                            if self.read_key() == "q":
                                STATE["quit"] = True
                        except Exception:
                            pass
                    now = time.monotonic()
                    if now - last >= 0.5:
                        last = now
                        STATE["frame"] += 1
                        live.update(self.layout())
                    await asyncio.sleep(0.05)
        finally:
            if can_cbreak and old is not None:
                try:
                    termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old)
                except Exception:
                    pass


async def run_async():
    ui = SimpleUI()
    loop = asyncio.get_running_loop()

    async def job():
        await loop.run_in_executor(None, main)

    task = asyncio.create_task(job())
    ui_task = asyncio.create_task(ui.run())
    done, pending = await asyncio.wait([task, ui_task], return_when=asyncio.FIRST_COMPLETED)
    for t in pending:
        t.cancel()


def siklus():
    log("BOT", "Faucetra.com " + EMAIL)
    s = make_session()
    try:
        csrf = get_csrf(s)
        solve_iconcaptcha(s)
        login(s, EMAIL, csrf)
        csrf = get_csrf(s)
        saldo_awal = get_main_balance(s)
        log("SALDO_AWAL", f"{saldo_awal:.8f} DOGE")
        if saldo_awal >= 0.00000001:
            auto_withdraw(s, csrf)
        cek_saldo(s)
        if claim(s, csrf):
            auto_withdraw(s, csrf)
        cd = parse_cooldown(s)
        cek_saldo(s)
        return cd if isinstance(cd, int) and cd > 0 else 1
    except Exception as e:
        log("ERROR", str(e)[:200])
        return 2


def main():
    while not STATE["quit"]:
        menit = siklus()
        if STATE["quit"]:
            break
        log("COOLDOWN", f"menunggu {menit} menit")
        STATE["status"] = "Menunggu Cooldown"
        sisa = max(1, int(menit)) * 60
        while sisa > 0 and not STATE["quit"]:
            STATE["detail"] = f"klaim berikut {sisa // 60}m {sisa % 60:02d}s"
            time.sleep(1)
            sisa -= 1


if __name__ == "__main__":
    try:
        asyncio.run(run_async())
    except KeyboardInterrupt:
        pass
