from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from firebase_admin import auth as firebase_auth
from sqlalchemy.orm import Session
from firebase_admin.auth import InvalidIdTokenError

from app.database import get_db, upsert_user

security = HTTPBearer()

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
):
    try:
        decoded = firebase_auth.verify_id_token(credentials.credentials)

        uid = decoded["uid"]
        email = decoded.get("email")

        if email:
            upsert_user(db, uid, email)

        return {
            "uid": uid,
            "email": email,
        }

    except InvalidIdTokenError:
        raise HTTPException(
            status_code=401,
            detail="Invalid Firebase token"
        )

    except Exception as e:
        print("Auth error:", str(e))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Firebase token",
        )