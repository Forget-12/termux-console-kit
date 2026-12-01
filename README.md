## Install di Termux

```sh
pkg update -y
pkg install python git -y
pip install -r requirements.txt
git clone <URL_REPO> faucetra
cd faucetra
python bot.py
```

Jika `config/email.json` belum ada, script akan meminta email secara manual lalu menyimpannya.

## Struktur

```text
bot.py                    entrypoint + UI + alur klaim
config/
  email.example.json      contoh email
  user_agent.example.json contoh user agent
modul/
  forget.py               logika solver Turnstile
  api.json                URL solver, sitekey, timeout, retry
requirements.txt
.gitignore
```

## Konfigurasi

- Email: `config/email.json` dibuat otomatis saat pertama kali dijalankan.
- User agent: `config/user_agent.json` dibuat otomatis jika belum ada.
- Solver: edit `modul/api.json` untuk mengganti `solver_url`, `sitekey`, `page_url`, timeout, dan retry.

## Multi akun

`multi.py` tersedia untuk menjalankan banyak akun sekaligus dengan membaca `email.txt` dan `proxy.txt`. Kedua file itu sengaja tidak ikut ter-commit untuk menjaga privasi — buat sendiri di lokal kamu.

## Catatan

Gunakan dengan bijak. Penulis tidak bertanggung jawab atas penyalahgunaan.
