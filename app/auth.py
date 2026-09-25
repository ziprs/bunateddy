from fastapi import Request

# username -> {password, role, nama}. DEMO ONLY: hardcoded + plaintext.
# Produksi: simpan hash password (bcrypt/argon2) di DB, bukan di kode.
USERS = {
    "budi.umum": {"password": "teddy123", "role": "staff_umum", "nama": "Budi Santoso"},
    "sari.finance": {"password": "teddy123", "role": "staff_finance", "nama": "Sari Melati"},
    "andi.super": {"password": "teddy123", "role": "supervisor", "nama": "Andi Wijaya"},
}

ROLE_LABELS = {
    "staff_umum": "Staff Umum",
    "staff_finance": "Staff Finance",
    "supervisor": "Supervisor",
}


def verify_user(username: str, password: str) -> dict | None:
    user = USERS.get(username)
    if user and user["password"] == password:
        return {"user_id": username, "role": user["role"], "nama": user["nama"]}
    return None


def get_current_user(request: Request) -> dict | None:
    """Baca user aktif dari sesi. Return None kalau belum login."""
    user_id = request.session.get("user_id")
    role = request.session.get("role")
    if not user_id or not role:
        return None
    return {
        "user_id": user_id,
        "role": role,
        "nama": request.session.get("nama", user_id),
        "role_label": ROLE_LABELS.get(role, role),
    }
