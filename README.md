# Foto ke Drive

Aplikasi web (Flask + Jinja2, Vercel) untuk mengambil foto lalu menyimpannya ke Google Drive: satu akun utama dan akun backup.

## Fitur

- Ambil foto dari kamera, diperkecil otomatis (maks. 1920 px, JPEG)
- Subfolder per unit di setiap akun
- Nama file sesuai isian (`16712` menjadi `16712.jpg`); nama ganda dalam satu unit ditolak
- Foto disalin ke semua akun aktif (utama dan backup)
- Login dengan username + kata sandi (dibuat admin); menu (burger di ponsel) berisi Beranda, Panduan, Keluar; tema terang/gelap dan preloader
- Halaman admin `/admin`: kelola pengguna, hubungkan akun, atur ID folder, riwayat unggahan
- Navigasi admin tanpa reload dengan preloader di bawah navbar
- Database: Google Spreadsheet (token akun terenkripsi)

## Struktur

```
.
├── api/
│   ├── index.py
│   └── templates/  base.html, foto.html, _skrip.html, panduan.html, masuk.html,
│                   login.html, admin_base.html, admin.html, pengguna.html, riwayat.html
├── requirements.txt
├── vercel.json
└── README.md
```

## Persiapan Google Cloud

1. Aktifkan **Google Drive API** dan **Google Sheets API**.
2. **Google Auth Platform > Audience**: status **In production**.
3. Pada OAuth Client ID (Web application), tambahkan redirect URI:
   `https://NAMA-PROJECT.vercel.app/oauth2/callback`
   (lokal: `http://localhost:5000/oauth2/callback`)
4. Buat spreadsheet kosong di akun pemilik `GOOGLE_REFRESH_TOKEN`. ID-nya ada di URL: `/spreadsheets/d/<ID>/edit`.

## Environment Variables

| Nama | Wajib | Keterangan |
|---|---|---|
| `GOOGLE_CLIENT_ID` | Ya | Client ID OAuth |
| `GOOGLE_CLIENT_SECRET` | Ya | Client Secret OAuth |
| `GOOGLE_REFRESH_TOKEN` | Ya | Token pemilik spreadsheet |
| `SPREADSHEET_ID` | Ya | ID spreadsheet database |
| `ADMIN_PASSWORD` | Ya | Kata sandi admin, panjang dan acak |
| `SECRET_KEY` | Ya | Teks acak minimal 32 karakter. Jika diganti, semua akun harus dihubungkan ulang |
| `DRIVE_FOLDER_ID` | Tidak | Folder cadangan bila belum ada akun di admin |

## Pemakaian

1. Redeploy, lalu buka `/admin`.
2. Klik **Hubungkan akun Google**. Akun pertama menjadi **utama**, berikutnya **backup**.
3. Isi **ID folder** tiap akun, klik **Simpan folder**.

## Pengguna

Di `/admin` > **Pengguna**, buat satu akun untuk tiap jabatan, misalnya username `bsmaset123` (kosong = dibuat otomatis). Saat pejabat berganti, username tetap dan cukup ubah **nama**; sebaiknya ganti juga kata sandinya. Pilih unit `Semua unit` bila orang itu boleh memilih unit sendiri. Jangan mengetik kata sandi langsung di spreadsheet, karena yang disimpan adalah hasil *hash*.

## Catatan Keamanan

- Jangan bagikan spreadsheet database ke orang lain.
- Unggah hanya bisa setelah login.
- Belum ada pembatasan percobaan login.
