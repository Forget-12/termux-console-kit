# Termux Console Kit

Kumpulan utilitas dashboard terminal berbasis Rich untuk Termux, dengan tampilan live, konfigurasi terpisah, dan modul yang mudah diganti.

## Fitur

- Tampilan terminal live memakai Rich (banner, panel status, tabel progres)
- Konfigurasi email dan user agent disimpan terpisah di `config/`
- Modul solver terpisah di `modul/` sehingga bisa diubah tanpa menyentuh entrypoint
- Tanpa panel log di tampilan utama
- Alur berjalan otomatis dengan siklus dan jeda yang bisa diatur

## Instalasi

```sh
pkg update -y
pkg install python git -y
pip install -r requirements.txt
git clone https://github.com/Forget-12/termux-console-kit.git
cd termux-console-kit
python bot.py
```

Saat pertama kali dijalankan, aplikasi akan meminta konfigurasi jika belum ada, lalu menyimpannya ke `config/`.

## Struktur

```text
bot.py                    entrypoint + UI + alur utama
config/
  email.example.json      contoh konfigurasi email
  user_agent.example.json contoh user agent
modul/
  forget.py               implementasi solver
  api.json                endpoint, timeout, dan retry
multi.py                  runner multi-akun
requirements.txt
.gitignore
```

## Konfigurasi

- `config/email.json` dan `config/user_agent.json` dibuat otomatis saat pertama kali dijalankan.
- `modul/api.json` berisi endpoint dan parameter solver — edit di sana untuk mengubah perilaku.

## Catatan

Gunakan secara bertanggung jawab. Penulis tidak bertanggung jawab atas penyalahgunaan.
