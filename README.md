# Foto ke Drive

Aplikasi web (Flask, Vercel) untuk mengambil foto lalu menyimpannya ke Google Drive pribadi.

## Fitur

- Ambil foto langsung dari kamera (depan/belakang) atau pilih dari galeri
- Foto diperkecil otomatis (maks. 1920 px, JPEG, maks. 4 MB)
- File di Drive tetap privat
- Unggah dilindungi PIN
- Nama file: `YYYYMMDD-HHMMSS-nama.jpg` (waktu WITA)

## Struktur

```
.
├── api/index.py       # Backend dan halaman web
├── requirements.txt
├── vercel.json
└── README.md
```

## Persiapan Google

1. Buka [Google Cloud Console](https://console.cloud.google.com/), buat atau pilih project.
2. Aktifkan **Google Drive API**.
3. Atur **OAuth consent screen**, lalu ubah statusnya ke **In production**. Pada status *Testing*, refresh token kedaluwarsa dalam 7 hari.
4. Buat **OAuth Client ID** tipe *Web application* dengan redirect URI `https://developers.google.com/oauthplayground`.
5. Buka [OAuth Playground](https://developers.google.com/oauthplayground):
   - Klik ikon roda gigi, centang **Use your own OAuth credentials**, isi Client ID dan Client Secret.
   - Masukkan scope `https://www.googleapis.com/auth/drive`, klik **Authorize APIs**, login dengan akun tujuan.
   - Klik **Exchange authorization code for tokens**, salin **refresh token**.

## Environment Variables

| Nama | Wajib | Keterangan |
|---|---|---|
| `GOOGLE_CLIENT_ID` | Ya | Client ID OAuth |
| `GOOGLE_CLIENT_SECRET` | Ya | Client Secret OAuth |
| `GOOGLE_REFRESH_TOKEN` | Ya | Dari OAuth Playground |
| `UPLOAD_PIN` | Ya | PIN unggah, buat yang panjang |
| `DRIVE_FOLDER_ID` | Tidak | ID folder dari URL `drive.google.com/drive/folders/<ID>`. Jika kosong, file masuk ke My Drive |

## Deploy ke Vercel

1. Push semua file ke repo GitHub.
2. Di Vercel, pilih **Add New > Project**, lalu impor repo.
3. Isi Environment Variables.
4. Klik **Deploy**. Jika variabel diubah setelahnya, lakukan **Redeploy**.

## Menjalankan Lokal

```bash
pip install -r requirements.txt
# set Environment Variables di terminal
python api/index.py
```

Buka `http://localhost:5000`. Kamera langsung hanya berjalan di HTTPS atau `localhost`.

## Pemecahan Masalah

| Gejala | Solusi |
|---|---|
| Environment Variables belum lengkap | Isi semua variabel wajib, lalu redeploy |
| PIN salah | Samakan dengan `UPLOAD_PIN` |
| Unggah ke Drive gagal | Cek log Vercel: `invalid_grant` berarti buat ulang refresh token; `404` berarti cek `DRIVE_FOLDER_ID` |
| Kamera tidak terbuka | Izinkan akses kamera di browser, atau pakai tombol galeri / kamera HP |

## Catatan Keamanan

- Jangan commit Client Secret, refresh token, atau PIN ke repo.
- Belum ada pembatasan percobaan PIN, jadi gunakan PIN panjang dan acak.
