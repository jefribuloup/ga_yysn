import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlencode

import requests
from cryptography.fernet import Fernet
from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, session, url_for
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

GOOGLE_CLIENT_ID     = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REFRESH_TOKEN = os.environ.get("GOOGLE_REFRESH_TOKEN", "")   # pemilik spreadsheet
DRIVE_FOLDER_ID      = os.environ.get("DRIVE_FOLDER_ID", "")
SPREADSHEET_ID       = os.environ.get("SPREADSHEET_ID", "")
ADMIN_PASSWORD       = os.environ.get("ADMIN_PASSWORD", "")
SECRET_KEY           = os.environ.get("SECRET_KEY", "")

SCOPE = "https://www.googleapis.com/auth/drive"
DRIVE = "https://www.googleapis.com/drive/v3"
TAB = {
    "akun": ["id", "email", "token", "folder_id", "peran", "aktif"],
    "unggahan": ["waktu", "unit", "file", "hasil", "pengguna"],
    "pengguna": ["username", "sandi", "nama", "jabatan", "unit", "aktif"],
}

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

SEMUA = "Semua unit"
MAX_BYTES = 4 * 1024 * 1024
WITA = timezone(timedelta(hours=8))

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.secret_key = SECRET_KEY or secrets.token_hex(32)
app.config.update(
    MAX_CONTENT_LENGTH=MAX_BYTES + 64 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL")),
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)
logging.basicConfig(level=logging.INFO)


# ── Google ────────────────────────────────────────────────────────────────────
def sesi(refresh_token: str):
    creds = Credentials(
        token=None, refresh_token=refresh_token,
        client_id=GOOGLE_CLIENT_ID, client_secret=GOOGLE_CLIENT_SECRET,
        token_uri="https://oauth2.googleapis.com/token", scopes=[SCOPE],
    )
    creds.refresh(Request())
    return AuthorizedSession(creds)


def cek(r, label: str):
    if not r.ok:
        raise RuntimeError(f"{label} {r.status_code}: {r.text[:400]}")
    return r.json()


def sandi() -> Fernet:
    if not SECRET_KEY:
        raise RuntimeError("SECRET_KEY belum diatur.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest()))


# ── Database spreadsheet ──────────────────────────────────────────────────────
def sheet_url(ekor: str = "") -> str:
    return f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}{ekor}"


def siapkan_db():
    """Buka sesi Sheets dan buat tab beserta header bila belum ada."""
    s = sesi(GOOGLE_REFRESH_TOKEN)
    info = cek(s.get(sheet_url(), params={"fields": "sheets.properties.title"}, timeout=30), "Sheets")
    ada = {x["properties"]["title"] for x in info.get("sheets", [])}
    for nama, header in TAB.items():
        if nama not in ada:
            cek(s.post(sheet_url(":batchUpdate"), json={"requests": [
                {"addSheet": {"properties": {"title": nama}}}]}, timeout=30), "Sheets tambah tab")
            cek(s.put(sheet_url(f"/values/{nama}!A1"), params={"valueInputOption": "RAW"},
                      json={"values": [header]}, timeout=30), "Sheets header")
    return s


def baca(s, tab: str) -> list:
    data = cek(s.get(sheet_url(f"/values/{tab}!A2:F"), timeout=30), "Sheets baca")
    n = len(TAB[tab])
    return [(r + [""] * n)[:n] for r in data.get("values", [])]


def baca_akun(s) -> list:
    return [dict(zip(TAB["akun"], r)) for r in baca(s, "akun") if r[0]]


def tulis(s, tab: str, data: list):
    kolom = TAB[tab]
    lama = len(baca(s, tab))
    rows = [[d[k] for k in kolom] for d in data]
    rows += [[""] * len(kolom)] * max(0, lama - len(rows))   # kosongkan sisa baris
    if rows:
        cek(s.put(sheet_url(f"/values/{tab}!A2"), params={"valueInputOption": "RAW"},
                  json={"values": rows}, timeout=30), "Sheets tulis")


def tulis_akun(s, akun: list):
    tulis(s, "akun", akun)


def baca_pengguna(s) -> list:
    return [dict(zip(TAB["pengguna"], r)) for r in baca(s, "pengguna") if r[0]]


def cari_pengguna(s, username: str):
    """Return pengguna aktif, atau None."""
    return next((u for u in baca_pengguna(s) if u["username"] == username and u["aktif"] == "1"), None)


def catat(s, row: list):
    cek(s.post(sheet_url("/values/unggahan!A1:append"), params={"valueInputOption": "RAW"},
               json={"values": [row]}, timeout=30), "Sheets catat")


# ── Drive ─────────────────────────────────────────────────────────────────────
def folder_unit(s, induk: str, unit: str) -> str:
    q = (f"name = '{unit}' and '{induk}' in parents and trashed = false "
         "and mimeType = 'application/vnd.google-apps.folder'")
    data = cek(s.get(f"{DRIVE}/files", params={
        "q": q, "fields": "files(id)", "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true"}, timeout=30), "Drive cari folder")
    if data.get("files"):
        return data["files"][0]["id"]
    return cek(s.post(f"{DRIVE}/files?supportsAllDrives=true", json={
        "name": unit, "parents": [induk],
        "mimeType": "application/vnd.google-apps.folder"}, timeout=30), "Drive buat folder")["id"]


def siapkan_tujuan(token: str, induk: str, unit: str):
    """Return (sesi, ID folder unit) untuk satu akun."""
    s = sesi(token)
    if induk:
        # Folder di Sampah tetap menerima unggahan, jadi harus ditolak di sini
        info = cek(s.get(f"{DRIVE}/files/{induk}", params={
            "fields": "trashed", "supportsAllDrives": "true"}, timeout=30), "Drive folder tujuan")
        if info.get("trashed"):
            raise RuntimeError(f"Folder tujuan {induk} ada di Sampah.")
    return s, folder_unit(s, induk or "root", unit)


def sudah_ada(s, folder: str, nama_file: str) -> bool:
    q = f"name = '{nama_file}' and '{folder}' in parents and trashed = false"
    data = cek(s.get(f"{DRIVE}/files", params={
        "q": q, "fields": "files(id)", "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true"}, timeout=30), "Drive cek nama")
    return bool(data.get("files"))


def unggah(s, folder: str, nama_file: str, data: bytes):
    meta = {"name": nama_file, "mimeType": "image/jpeg", "parents": [folder]}
    batas = "foto_boundary_7f3a9c"
    body = (
        f"--{batas}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(meta)}\r\n--{batas}\r\nContent-Type: image/jpeg\r\n\r\n"
    ).encode() + data + f"\r\n--{batas}--".encode()
    hasil = cek(s.post("https://www.googleapis.com/upload/drive/v3/files"
               "?uploadType=multipart&fields=id,trashed,size&supportsAllDrives=true",
               data=body, headers={"Content-Type": f"multipart/related; boundary={batas}"},
               timeout=60), "Drive unggah")
    # Sukses hanya bila file utuh dan tidak berada di Sampah
    if hasil.get("trashed") or int(hasil.get("size", 0)) != len(data):
        raise RuntimeError(f"Drive unggah tidak valid: {hasil}")


def daftar_tujuan(s):
    """Akun aktif dari spreadsheet (utama dulu); jika kosong, pakai akun dari env."""
    akun = [a for a in baca_akun(s) if a["aktif"] == "1"] if s else []
    akun.sort(key=lambda a: a["peran"] != "utama")
    if not akun:
        return [("akun env", lambda: GOOGLE_REFRESH_TOKEN, DRIVE_FOLDER_ID)]
    # Akun utama tanpa ID folder memakai DRIVE_FOLDER_ID (bila diisi), bukan langsung My Drive
    return [(a["email"], lambda t=a["token"]: sandi().decrypt(t.encode()).decode(),
             a["folder_id"] or (DRIVE_FOLDER_ID if a["peran"] == "utama" else ""))
            for a in akun]


# ── Halaman foto ──────────────────────────────────────────────────────────────
def gagal(pesan: str, kode: int):
    return jsonify({"success": False, "error": pesan}), kode


def wajib_login(fn):
    @wraps(fn)
    def bungkus(*a, **k):
        if not session.get("user"):
            return redirect(url_for("masuk"))
        return fn(*a, **k)
    return bungkus


@app.route("/")
@wajib_login
def index():
    u = session["user"]
    return render_template("foto.html", units=UNIT if u["unit"] == SEMUA else [u["unit"]])


@app.route("/panduan")
@wajib_login
def panduan():
    return render_template("panduan.html")


@app.route("/login", methods=["GET", "POST"])
def masuk():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        try:
            if not (SPREADSHEET_ID and SECRET_KEY):
                raise RuntimeError("SPREADSHEET_ID atau SECRET_KEY belum diatur.")
            u = cari_pengguna(siapkan_db(), username)
            if u and check_password_hash(u["sandi"], request.form.get("password", "")):
                session.clear()
                session.permanent = True
                session["user"] = {k: u[k] for k in ("username", "nama", "jabatan", "unit")}
                session["user"]["v"] = u["sandi"][-12:]   # berubah bila kata sandi diganti
                return redirect(url_for("index"))
            flash("Username atau kata sandi salah.")
        except Exception:
            logging.exception("Login gagal")
            flash("Login belum bisa dipakai. Hubungi admin.")
    return render_template("masuk.html", username=request.form.get("username", ""))


@app.route("/logout", methods=["POST"])
def keluar():
    session.clear()
    return redirect(url_for("masuk"))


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
    login = session.get("user")
    if not login:
        return gagal("Sesi habis. Silakan login lagi.", 401)
    unit = request.form.get("unit", "") if login["unit"] == SEMUA else login["unit"]
    if unit not in UNIT:
        return gagal("Pilih unit terlebih dahulu.", 422)

    nama = re.sub(r"\.jpe?g$", "", request.form.get("nama", "").strip(), flags=re.I).strip()
    if not re.fullmatch(r"[A-Za-z0-9 ._()-]{1,60}", nama):
        return gagal("Isi nama file (huruf, angka, spasi, titik, - _ atau kurung; maks. 60).", 422)
    waktu = datetime.now(WITA)
    nama_file = f"{nama}.jpg"
    try:
        db = siapkan_db()
        u = cari_pengguna(db, login["username"])
        if not u or u["unit"] != login["unit"] or u["sandi"][-12:] != login.get("v"):
            session.clear()
            return gagal("Akun berubah atau dinonaktifkan. Login lagi.", 401)
        tujuan = daftar_tujuan(db)
    except Exception:
        logging.exception("Database gagal dibaca")
        return gagal("Database gagal dibaca. Cek log Vercel.", 500)

    # Periksa nama di semua akun dulu, baru unggah
    hasil, siap, sukses = [], [], 0
    for email, token, folder in tujuan:
        try:
            drive, fid = siapkan_tujuan(token(), folder, unit)
            if sudah_ada(drive, fid, nama_file):
                return gagal(f"Nama {nama_file} sudah dipakai di unit ini.", 409)
            siap.append((email, drive, fid))
        except Exception:
            logging.exception("Akun gagal diakses: %s", email)
            hasil.append(f"{email}: GAGAL")

    for email, drive, fid in siap:
        try:
            unggah(drive, fid, nama_file, data)
            sukses += 1
            hasil.append(f"{email}: OK https://drive.google.com/drive/folders/{fid}")
        except Exception:
            logging.exception("Unggah gagal ke %s", email)
            hasil.append(f"{email}: GAGAL")

    if db:
        try:
            catat(db, [f"{waktu:%Y-%m-%d %H:%M:%S}", unit, nama_file, "; ".join(hasil), f'{u["jabatan"]} ({u["nama"]})'])
        except Exception:
            logging.exception("Gagal mencatat riwayat")

    if not sukses:
        return gagal("Unggah ke Drive gagal. Cek log Vercel.", 500)
    out = {"success": True}
    if sukses < len(tujuan):
        out["peringatan"] = f"Tersimpan di {sukses} dari {len(tujuan)} akun. Hubungi admin."
    return jsonify(out)


# ── Galeri ────────────────────────────────────────────────────────────────────
_utama = {"s": None, "folder": "", "habis": 0}


def drive_utama(db=None):
    """Sesi Drive akun utama dan folder tujuannya, disimpan 5 menit agar thumbnail cepat."""
    if db or time.time() > _utama["habis"]:
        _, token, folder = daftar_tujuan(db or siapkan_db())[0]
        _utama.update(s=sesi(token()), folder=folder or "root", habis=time.time() + 300)
    return _utama["s"], _utama["folder"]


def cari_drive(s, q: str, fields: str) -> list:
    hasil, lanjut = [], None
    while True:
        params = {"q": q, "fields": f"nextPageToken,files({fields})", "pageSize": 1000,
                  "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
        if lanjut:
            params["pageToken"] = lanjut
        data = cek(s.get(f"{DRIVE}/files", params=params, timeout=30), "Drive daftar")
        hasil += data.get("files", [])
        lanjut = data.get("nextPageToken")
        if not lanjut:
            return hasil


def tanda(username: str, file_id: str) -> str:
    return hmac.new(app.secret_key.encode(), f"{username}:{file_id}".encode(), hashlib.sha256).hexdigest()[:32]


@app.route("/galeri")
@wajib_login
def galeri():
    login, foto, error = session["user"], [], ""
    try:
        db = siapkan_db()
        u = cari_pengguna(db, login["username"])
        if not u or u["unit"] != login["unit"] or u["sandi"][-12:] != login.get("v"):
            session.clear()
            return redirect(url_for("masuk"))
        s, induk = drive_utama(db)
        nama = " or ".join(f"name = '{x}'" for x in (UNIT if login["unit"] == SEMUA else [login["unit"]]))
        folder = {x["id"]: x["name"] for x in cari_drive(
            s, f"({nama}) and '{induk}' in parents and trashed = false "
               "and mimeType = 'application/vnd.google-apps.folder'", "id,name")}
        if folder:
            di = " or ".join(f"'{i}' in parents" for i in folder)
            data = cari_drive(s, f"({di}) and trashed = false and mimeType = 'image/jpeg'",
                              "id,name,parents,createdTime")
            for x in sorted(data, key=lambda x: x["createdTime"], reverse=True):
                waktu = datetime.fromisoformat(x["createdTime"].replace("Z", "+00:00")).astimezone(WITA)
                foto.append({"nama": x["name"], "unit": folder.get(x["parents"][0], ""),
                             "waktu": f"{waktu:%d/%m/%Y %H:%M}",
                             "url": url_for("galeri_foto", file_id=x["id"], t=tanda(login["username"], x["id"]))})
    except Exception:
        logging.exception("Galeri gagal dimuat")
        error = "Galeri gagal dimuat. Muat ulang halaman atau hubungi admin."
    return render_template("galeri.html", foto=foto, error=error)


@app.route("/galeri/foto/<file_id>")
@wajib_login
def galeri_foto(file_id):
    # Tanda hanya dibuat oleh halaman galeri, jadi file lain di Drive tidak bisa diambil
    if not hmac.compare_digest(request.args.get("t", ""), tanda(session["user"]["username"], file_id)):
        abort(404)
    try:
        s, _ = drive_utama()
        url = f"{DRIVE}/files/{file_id}"
        link = None
        if not request.args.get("besar"):
            link = cek(s.get(url, params={"fields": "thumbnailLink", "supportsAllDrives": "true"},
                             timeout=30), "Drive thumbnail").get("thumbnailLink")
        r = (s.get(re.sub(r"=s\d+$", "=s480", link), timeout=30) if link
             else s.get(url, params={"alt": "media", "supportsAllDrives": "true"}, timeout=30))
        r.raise_for_status()
    except Exception:
        logging.exception("Galeri: foto gagal diambil")
        abort(404)
    return Response(r.content, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ── Admin ─────────────────────────────────────────────────────────────────────
@app.context_processor
def pasang_csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return {"csrf": session["csrf"]}


@app.before_request
def cek_csrf():
    # Keluar selalu diizinkan, walau halaman sudah kedaluwarsa (cookie sudah SameSite=Lax)
    if request.method != "POST" or request.path in ("/logout", "/admin/logout"):
        return None
    if hmac.compare_digest(request.form.get("csrf", "").encode(), session.get("csrf", "x").encode()):
        return None
    pesan = "Halaman sudah kedaluwarsa. Muat ulang, lalu ulangi."
    if request.path == "/upload":
        return gagal(pesan, 400)
    flash(pesan, "error")
    if request.path == "/login":
        return redirect(url_for("masuk"))
    if request.path == "/admin/login":
        return redirect(url_for("login"))
    return redirect(url_for("pengguna" if request.path == "/admin/pengguna" else "admin"))


def wajib_admin(fn):
    @wraps(fn)
    def bungkus(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("login"))
        return fn(*a, **k)
    return bungkus


@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if not (ADMIN_PASSWORD and SECRET_KEY):
            flash("ADMIN_PASSWORD atau SECRET_KEY belum diatur.")
        elif hmac.compare_digest(request.form.get("password", "").encode(), ADMIN_PASSWORD.encode()):
            session.clear()
            session.permanent = True
            session["admin"] = True
            return redirect(url_for("admin"))
        else:
            flash("Kata sandi salah.")
    return render_template("login.html")


@app.route("/admin/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/admin")
@wajib_admin
def admin():
    akun = []
    try:
        if not SPREADSHEET_ID:
            raise RuntimeError("SPREADSHEET_ID belum diatur.")
        db = siapkan_db()
        akun = baca_akun(db)
    except Exception as e:
        logging.exception("Admin: database gagal")
        flash(f"Database gagal dibaca: {e}", "error")
    return render_template("admin.html", akun=akun)


@app.route("/admin/riwayat")
@wajib_admin
def riwayat():
    data = []
    try:
        if not SPREADSHEET_ID:
            raise RuntimeError("SPREADSHEET_ID belum diatur.")
        data = baca(siapkan_db(), "unggahan")[-20:][::-1]
    except Exception as e:
        logging.exception("Riwayat: database gagal")
        flash(f"Database gagal dibaca: {e}", "error")
    return render_template("riwayat.html", riwayat=data)


@app.route("/admin/akun/<id>", methods=["POST"])
@wajib_admin
def ubah_akun(id):
    try:
        db = siapkan_db()
        akun = baca_akun(db)
        a = next((x for x in akun if x["id"] == id), None)
        if not a:
            abort(404)
        aksi = request.form.get("aksi")
        if aksi == "folder":
            folder = request.form.get("folder_id", "").strip()
            if folder:
                if not re.fullmatch(r"[A-Za-z0-9_-]+", folder):
                    raise ValueError("Tempel ID folder saja, bukan URL.")
                s = sesi(sandi().decrypt(a["token"].encode()).decode())
                info = cek(s.get(f"{DRIVE}/files/{folder}", params={
                    "fields": "mimeType,trashed,capabilities(canAddChildren)",
                    "supportsAllDrives": "true"}, timeout=30), "Folder")
                if (info["mimeType"] != "application/vnd.google-apps.folder"
                        or info.get("trashed")
                        or not info["capabilities"]["canAddChildren"]):
                    raise ValueError("ID itu bukan folder yang bisa diisi akun ini.")
            a["folder_id"] = folder
        elif aksi == "utama":
            for x in akun:
                x["peran"] = "backup"
            a["peran"], a["aktif"] = "utama", "1"
        elif aksi == "aktif" and a["peran"] != "utama":
            a["aktif"] = "0" if a["aktif"] == "1" else "1"
        elif aksi == "hapus" and a["peran"] != "utama":
            akun.remove(a)
        tulis_akun(db, akun)
        flash("Tersimpan.")
    except (RuntimeError, ValueError) as e:
        logging.exception("Admin: ubah akun gagal")
        flash(f"Gagal: {e}", "error")
    return redirect(url_for("admin"))


@app.route("/admin/hubungkan", methods=["POST"])
@wajib_admin
def hubungkan():
    session["state"] = secrets.token_urlsafe(24)
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": url_for("callback", _external=True),
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent select_account",
        "state": session["state"],
    }))


@app.route("/oauth2/callback")
@wajib_admin
def callback():
    state = session.pop("state", None)
    if not state or request.args.get("state") != state or not request.args.get("code"):
        flash("Penghubungan akun dibatalkan atau tidak valid.")
        return redirect(url_for("admin"))
    try:
        tok = cek(requests.post("https://oauth2.googleapis.com/token", data={
            "code": request.args["code"],
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": url_for("callback", _external=True),
            "grant_type": "authorization_code"}, timeout=30), "Token")
        refresh = tok["refresh_token"]
        email = cek(sesi(refresh).get(f"{DRIVE}/about", params={"fields": "user(emailAddress)"},
                                      timeout=30), "Profil")["user"]["emailAddress"]
        enkripsi = sandi().encrypt(refresh.encode()).decode()
        db = siapkan_db()
        akun = baca_akun(db)
        lama = next((a for a in akun if a["email"] == email), None)
        if lama:
            lama["token"] = enkripsi
        else:
            akun.append({"id": secrets.token_hex(4), "email": email, "token": enkripsi,
                         "folder_id": "", "peran": "backup" if akun else "utama", "aktif": "1"})
        tulis_akun(db, akun)
        flash(f"Akun {email} terhubung.")
    except Exception as e:
        logging.exception("Callback OAuth gagal")
        flash(f"Gagal menghubungkan akun: {e}", "error")
    return redirect(url_for("admin"))


@app.route("/admin/pengguna", methods=["GET", "POST"])
@wajib_admin
def pengguna():
    daftar = []
    try:
        db = siapkan_db()
        daftar = baca_pengguna(db)
        if request.method == "POST":
            f = request.form
            aksi = f.get("aksi")
            u = next((x for x in daftar if x["username"] == f.get("id")), None)
            if aksi == "tambah":
                u = {"username": "", "sandi": "", "aktif": "1"}
            elif not u:
                raise ValueError("Akun tidak ditemukan.")

            if aksi in ("tambah", "simpan"):
                nama, jabatan, unit = (f.get(k, "").strip() for k in ("nama", "jabatan", "unit"))
                sandi_baru = f.get("password", "")
                username = f.get("username", "").strip().lower() or u["username"] or secrets.token_hex(4)
                if not re.fullmatch(r"[a-z0-9._-]{3,30}", username):
                    raise ValueError("Username 3-30 karakter: huruf, angka, titik, - atau _.")
                if any(x is not u and x["username"] == username for x in daftar):
                    raise ValueError("Username sudah dipakai.")
                jabatan = " ".join(jabatan.split())
                if not nama or not jabatan or unit not in UNIT + [SEMUA]:
                    raise ValueError("Nama, jabatan, dan unit wajib diisi.")
                if (aksi == "tambah" or sandi_baru) and len(sandi_baru) < 8:
                    raise ValueError("Kata sandi minimal 8 karakter.")
                u.update(username=username, nama=nama[:80], jabatan=jabatan[:80], unit=unit)
                if sandi_baru:
                    u["sandi"] = generate_password_hash(sandi_baru, method="pbkdf2:sha256")
                if aksi == "tambah":
                    daftar.append(u)
            elif aksi == "aktif":
                u["aktif"] = "0" if u["aktif"] == "1" else "1"
            elif aksi == "hapus":
                daftar.remove(u)
            tulis(db, "pengguna", daftar)
            flash("Tersimpan.")
            return redirect(url_for("pengguna"))
    except (RuntimeError, ValueError) as e:
        logging.exception("Admin: pengguna gagal")
        flash(f"Gagal: {e}", "error")
        if request.method == "POST":
            return redirect(url_for("pengguna"))
    return render_template("pengguna.html", daftar=daftar, pilihan=UNIT + [SEMUA])


if __name__ == "__main__":
    app.run(debug=True)
