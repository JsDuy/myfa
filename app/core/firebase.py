# app/core/firebase.py
import firebase_admin
from firebase_admin import credentials, db, auth
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
cred_path = BASE_DIR / "firebase_key.json"

def initialize_firebase():
    """Khởi tạo Firebase Admin SDK (có thể gọi nhiều lần)"""
    if not firebase_admin._apps:
        cred = credentials.Certificate(str(cred_path))
        firebase_admin.initialize_app(
            cred,
            {
                "databaseURL": "https://healthwatch-iot-default-rtdb.asia-southeast1.firebasedatabase.app/"
            }
        )
        print("✅ Firebase Admin initialized")
    return firebase_admin.get_app()

def get_db_ref(path: str):
    return db.reference(path)

# Tự động khởi tạo khi import (giữ nguyên để tương thích với main.py)
initialize_firebase()