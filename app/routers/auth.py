# app/routers/auth.py
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database import get_db
from app import models
from app.auth.auth import get_current_user
from pydantic import BaseModel
from typing import Optional
from datetime import datetime  # ✅ THÊM IMPORT NÀY
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])

class SyncUserRequest(BaseModel):
    uid: str
    email: str
    display_name: Optional[str] = None

@router.post("/sync-user")
def sync_user(
    payload: SyncUserRequest,
    # ❌ KHÔNG dùng current_user vì user chưa có token
    # current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Đồng bộ user từ Firebase Auth sang PostgreSQL
    Không yêu cầu authentication vì user mới chưa có token
    """
    try:
        logger.info(f"Syncing user: {payload.uid} - {payload.email}")
        
        # Kiểm tra user đã tồn tại chưa
        existing_user = db.query(models.User).filter(
            models.User.uid == payload.uid
        ).first()
        
        if existing_user:
            # Cập nhật email nếu cần
            if existing_user.email != payload.email:
                existing_user.email = payload.email
                db.commit()
                logger.info(f"Updated existing user: {payload.uid}")
            return {
                "message": "User already exists, updated",
                "uid": payload.uid,
                "email": existing_user.email
            }
        
        # Tạo user mới
        new_user = models.User(
            uid=payload.uid,
            email=payload.email,
            created_at=datetime.utcnow()  # ✅ ĐÃ CÓ DATETIME
        )
        
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        
        logger.info(f"Created new user in PostgreSQL: {payload.uid}")
        
        return {
            "message": "User synced successfully",
            "uid": new_user.uid,
            "email": new_user.email
        }
        
    except Exception as e:
        logger.error(f"Error syncing user: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to sync user: {str(e)}"
        )