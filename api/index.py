import io
import json
import html
import logging
import os
import re
from datetime import datetime, timedelta, timezone

from flask import Flask, request, jsonify
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

GOOGLE_CLIENT_ID     = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REFRESH_TOKEN = os.environ.get("GOOGLE_REFRESH_TOKEN", "")
DRIVE_FOLDER_ID      = os.environ.get("DRIVE_FOLDER_ID", "")

UNIT = [
    "Universitas Bosowa",
    "Politeknik Bosowa",
    "Bosowa School Makassar",
    "Sekolah Alam Bosowa",
    "Sekolah Bosowa Bina Insani (Bogor)",
    "Sekolah Bosowa Al-Azhar Cilegon",
    "Yayasan Aksa Mahmud",
    "Klinik Pratama Bosowa",
    "Bosowa Peduli",
    "Business Center Unibos",
    "Masjid Agung 45",
]

MAX_BYTES = 4 * 1024 * 1024          # batas body request Vercel ~4,5 MB
app.config["MAX_CONTENT_LENGTH"] = MAX_BYTES + 64 * 1024
WITA = timezone(timedelta(hours=8))


def drive_session():
    creds = Credentials(
        token=None,
        refresh_token=GOOGLE_REFRESH_TOKEN,
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/drive"],
    )
    creds.refresh(Request())
    return AuthorizedSession(creds)


def folder_unit(sess, unit: str) -> str:
    """Return ID subfolder unit, buat bila belum ada."""
    api = "https://www.googleapis.com/drive/v3/files"
    induk = DRIVE_FOLDER_ID or "root"
    q = (f"name = '{unit}' and '{induk}' in parents and trashed = false "
         "and mimeType = 'application/vnd.google-apps.folder'")
    r = sess.get(api, params={"q": q, "fields": "files(id)", "supportsAllDrives": "true",
                              "includeItemsFromAllDrives": "true"}, timeout=30)
    if not r.ok:
        raise RuntimeError(f"Drive cari folder {r.status_code}: {r.text[:400]}")
    ada = r.json().get("files")
    if ada:
        return ada[0]["id"]
    r = sess.post(api + "?supportsAllDrives=true", json={
        "name": unit, "parents": [induk], "mimeType": "application/vnd.google-apps.folder"}, timeout=30)
    if not r.ok:
        raise RuntimeError(f"Drive buat folder {r.status_code}: {r.text[:400]}")
    return r.json()["id"]


def upload_to_drive(filename: str, data: bytes, unit: str) -> str:
    """Unggah JPEG ke subfolder unit di Drive. File tetap privat."""
    sess = drive_session()
    meta = {"name": filename, "mimeType": "image/jpeg", "parents": [folder_unit(sess, unit)]}

    boundary = "foto_boundary_7f3a9c"
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(meta)}\r\n--{boundary}\r\nContent-Type: image/jpeg\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--".encode("utf-8")

    r = sess.post(
        "https://www.googleapis.com/upload/drive/v3/files"
        "?uploadType=multipart&fields=id,webViewLink&supportsAllDrives=true",
        data=body,
        headers={"Content-Type": f"multipart/related; boundary={boundary}"},
        timeout=60,
    )
    if not r.ok:
        raise RuntimeError(f"Drive {r.status_code}: {r.text[:400]}")
    return r.json()["webViewLink"]


def gagal(pesan: str, kode: int):
    return jsonify({"success": False, "error": pesan}), kode


HTML = r"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Foto ke Drive</title>
<style>
  :root { color-scheme: light dark; --bg:#eef1f4; --card:#fff; --fg:#14202b; --line:#c4ced7; --accent:#0b6e5f; }
  @media (prefers-color-scheme: dark) { :root { --bg:#10181f; --card:#18232c; --fg:#e8eef3; --line:#33424f; --accent:#178a76; } }
  * { box-sizing:border-box; }
  body { margin:0; min-height:100dvh; background:var(--bg); color:var(--fg); font:16px/1.5 system-ui, sans-serif;
    display:flex; align-items:center; justify-content:center;
    padding:max(16px, env(safe-area-inset-top)) 16px max(16px, env(safe-area-inset-bottom)); }
  main { width:100%; max-width:480px; }
  h1 { font-size:clamp(19px, 2.5vw, 26px); line-height:1.25; margin:0 0 16px; }
  .isi { display:grid; gap:12px; }
  .layar { width:100%; aspect-ratio:3/4; max-height:54dvh; background:#000; border-radius:14px; overflow:hidden; }
  .layar video, .layar img { width:100%; height:100%; object-fit:contain; display:block; }
  [hidden] { display:none !important; }
  .panel { display:flex; flex-direction:column; gap:10px; min-width:0; }
  select, input, button { font:inherit; width:100%; min-height:48px; padding:10px 14px; border-radius:10px; border:1.5px solid var(--line); background:var(--card); color:inherit; }
  button { cursor:pointer; }
  button.utama { background:var(--accent); border-color:var(--accent); color:#fff; font-weight:600; }
  button:disabled { opacity:.5; cursor:default; }
  select:focus-visible, input:focus-visible, button:focus-visible { outline:3px solid var(--accent); outline-offset:2px; }
  #status { min-height:1.5em; overflow-wrap:anywhere; }
  /* Tablet */
  @media (min-width:600px) {
    main { max-width:640px; }
    .layar { aspect-ratio:4/3; }
  }
  /* Laptop, desktop, dan layar mendatar */
  @media (min-width:900px), (orientation:landscape) and (min-width:600px) {
    main { max-width:1080px; }
    .isi { grid-template-columns:minmax(0, 1fr) clamp(220px, 28vw, 320px); gap:20px; align-items:start; }
    .layar { aspect-ratio:4/3; max-height:calc(100dvh - 100px); }
  }
</style>
</head>
<body>
<main>
<h1>Ambil foto, simpan ke Google Drive</h1>
<div class="isi">
<div class="layar">
  <video id="video" autoplay playsinline muted></video>
  <img id="hasil" alt="Hasil foto" hidden>
</div>

<div class="panel">
<button id="ambil" class="utama" disabled>Ambil foto</button>
<button id="balik">Ganti kamera</button>
<button id="ulang" hidden>Foto ulang</button>
<select id="unit" aria-label="Unit" required>
  <option value="">-- Pilih unit --</option>__OPSI_UNIT__
</select>
<input id="nama" type="text" placeholder="Nama file (opsional)" maxlength="60">
<button id="simpan" class="utama" disabled>Simpan ke Drive</button>
<div id="status" role="status"></div>
</div>
</div>
</main>

<script>
const $ = id => document.getElementById(id);
const video = $('video'), hasil = $('hasil'), status = $('status');
let stream = null, arah = 'environment', foto = null;

function matikanKamera() {
  if (stream) stream.getTracks().forEach(t => t.stop());
  stream = null;
}

async function nyalakanKamera() {
  matikanKamera();
  $('ambil').disabled = true;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: arah, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false });
    video.srcObject = stream;
  } catch (e) {
    status.textContent = 'Kamera tidak bisa dibuka. Izinkan akses kamera lalu muat ulang halaman.';
  }
}
video.onloadedmetadata = () => { $('ambil').disabled = false; };

// Perkecil ke maks. 1920 px dan jadikan JPEG agar di bawah batas Vercel
function keJpeg(sumber, w, h) {
  const skala = Math.min(1, 1920 / Math.max(w, h));
  const c = document.createElement('canvas');
  c.width = Math.round(w * skala); c.height = Math.round(h * skala);
  c.getContext('2d').drawImage(sumber, 0, 0, c.width, c.height);
  return new Promise(ok => c.toBlob(ok, 'image/jpeg', 0.85));
}

function tampilkan(blob) {
  foto = blob;
  URL.revokeObjectURL(hasil.src);
  hasil.src = URL.createObjectURL(blob);
  hasil.hidden = false; video.hidden = true;
  $('ambil').hidden = $('balik').hidden = true;
  $('ulang').hidden = false; $('simpan').disabled = false;
  status.textContent = '';
  matikanKamera();
}

function ulang() {
  foto = null;
  hasil.hidden = true; video.hidden = false;
  $('ambil').hidden = $('balik').hidden = false;
  $('ulang').hidden = true; $('simpan').disabled = true;
  nyalakanKamera();
}

$('ambil').onclick = async () => tampilkan(await keJpeg(video, video.videoWidth, video.videoHeight));
$('balik').onclick = () => { arah = arah === 'environment' ? 'user' : 'environment'; nyalakanKamera(); };
$('ulang').onclick = () => { status.textContent = ''; ulang(); };

$('simpan').onclick = async () => {
  if (!foto) return;
  if (!$('unit').value) {
    status.textContent = 'Pilih unit terlebih dahulu.';
    $('unit').focus();
    return;
  }
  const tombol = ['simpan', 'ulang'].map($);
  tombol.forEach(b => b.disabled = true);
  status.textContent = 'Menyimpan...';
  const fd = new FormData();
  fd.append('file', foto, 'foto.jpg');
  fd.append('nama', $('nama').value);
  fd.append('unit', $('unit').value);
  let berhasil = false;
  try {
    const res = await fetch('/upload', { method: 'POST', body: fd });
    const j = await res.json();
    if (!j.success) throw new Error(j.error);
    berhasil = true;
  } catch (e) {
    status.textContent = 'Gagal menyimpan: ' + e.message;
  }
  tombol.forEach(b => b.disabled = false);
  if (berhasil) {
    $('nama').value = '';
    ulang();
    status.textContent = 'Foto tersimpan di Google Drive.';
  }
};

nyalakanKamera();
</script>
</body>
</html>"""


@app.route("/", methods=["GET"])
def index():
    opsi = "".join(f"<option>{html.escape(u)}</option>" for u in UNIT)
    return HTML.replace("__OPSI_UNIT__", opsi), 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/upload", methods=["POST"])
def upload():
    if not (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET and GOOGLE_REFRESH_TOKEN):
        return gagal("Environment Variables belum lengkap.", 500)
    f = request.files.get("file")
    if not f:
        return gagal("Foto tidak ditemukan.", 422)
    data = f.read()
    if not data.startswith(b"\xff\xd8\xff"):
        return gagal("File harus berupa JPEG.", 422)
    if len(data) > MAX_BYTES:
        return gagal("Ukuran foto maksimal 4 MB.", 422)

    unit = request.form.get("unit", "")
    if unit not in UNIT:
        return gagal("Pilih unit terlebih dahulu.", 422)

    nama = re.sub(r"[^A-Za-z0-9._-]", "_", request.form.get("nama", "").strip())[:60] or "foto"
    stamp = datetime.now(WITA).strftime("%Y%m%d-%H%M%S")
    try:
        url = upload_to_drive(f"{stamp}-{nama}.jpg", data, unit)
    except Exception:
        logging.exception("Error di /upload")
        return gagal("Unggah ke Drive gagal. Cek log Vercel.", 500)
    return jsonify({"success": True, "url": url})


if __name__ == "__main__":
    app.run(debug=True)
