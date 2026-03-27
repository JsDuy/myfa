# app/scripts/set_admin.py
import sys
import os

# Thêm đường dẫn gốc vào sys.path để import module app
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from app.core.firebase import initialize_firebase
from firebase_admin import auth

def set_admin():
    """Set admin claims cho user"""
    try:
        # Khởi tạo Firebase
        initialize_firebase()
        print("✅ Firebase initialized")
        
        # UID của user cần set admin
        uid = "ex5q2nUN1xaejCvMaid9IEJuXFc2"
        
        # Set custom claims
        auth.set_custom_user_claims(uid, {"admin": True})
        print(f"✅ Đã set admin cho UID: {uid}")
        
        # Verify
        user = auth.get_user(uid)
        print(f"📝 User email: {user.email}")
        print(f"📝 Custom claims: {user.custom_claims}")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    set_admin()