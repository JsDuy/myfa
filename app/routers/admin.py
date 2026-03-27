# app/routers/admin.py
from fastapi import APIRouter, Depends, HTTPException, status, Query
from firebase_admin import auth as firebase_auth
from app.auth.auth import get_current_user
from app.core.firebase import get_db_ref
from app.database import get_db
from sqlalchemy.orm import Session
from app import models, schemas
from typing import List, Optional
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["Admin"])

# ====================== DEPENDENCY ADMIN ONLY ======================
async def get_current_admin(current_user=Depends(get_current_user)):
    """Kiểm tra user có quyền admin không"""
    try:
        logger.info(f"Checking admin for user: {current_user.get('uid')}")
        user_record = firebase_auth.get_user(current_user["uid"])
        claims = user_record.custom_claims or {}
        logger.info(f"User claims: {claims}")
        
        if not claims.get("admin", False):
            logger.warning(f"User {current_user['uid']} is not admin")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ admin mới được truy cập"
            )
        logger.info(f"User {current_user['uid']} is admin")
        return current_user
    except Exception as e:
        logger.error(f"Admin check error: {e}")
        raise HTTPException(status_code=403, detail="Không phải admin")

# ====================== USERS MANAGEMENT ======================
@router.get("/users")
def get_all_users(
    admin=Depends(get_current_admin), 
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0)
):
    """Lấy danh sách users từ PostgreSQL"""
    try:
        logger.info("Fetching all users")
        users = db.query(models.User).offset(offset).limit(limit).all()
        logger.info(f"Found {len(users)} users from PostgreSQL")
        
        result = []
        for user in users:
            # Lấy thông tin từ Firebase Auth claims
            is_admin = False
            try:
                firebase_user = firebase_auth.get_user(user.uid)
                claims = firebase_user.custom_claims or {}
                is_admin = claims.get("admin", False)
            except Exception as e:
                logger.warning(f"Could not fetch Firebase Auth for {user.uid}: {e}")
            
            result.append({
                "uid": user.uid,
                "email": user.email,
                "displayName": None,
                "is_admin": is_admin,
                "created_at": user.created_at.isoformat() if user.created_at else None
            })
        
        return result
    except Exception as e:
        logger.error(f"Error fetching users: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/users/{uid}")
def delete_user(
    uid: str, 
    admin=Depends(get_current_admin), 
    db: Session = Depends(get_db)
):
    """Xóa user khỏi hệ thống (PostgreSQL + Firebase Auth)"""
    # Không cho xóa chính mình
    if uid == admin["uid"]:
        raise HTTPException(400, detail="Không thể xóa tài khoản admin đang đăng nhập")
    
    # 1. Xóa trên PostgreSQL
    user = db.query(models.User).filter(models.User.uid == uid).first()
    if user:
        # Xóa các device member
        if hasattr(models, 'DeviceMember'):
            db.query(models.DeviceMember).filter(models.DeviceMember.user_uid == uid).delete()
        # Xóa user
        db.delete(user)
        db.commit()
        logger.info(f"Deleted user {uid} from PostgreSQL")
    else:
        logger.warning(f"User {uid} not found in PostgreSQL")
    
    # 2. Xóa trên Firebase Auth
    try:
        firebase_auth.delete_user(uid)
        logger.info(f"Deleted user {uid} from Firebase Auth")
    except Exception as e:
        logger.error(f"Error deleting from Firebase Auth: {e}")
        # Nếu không xóa được từ Firebase Auth, vẫn trả về thành công vì đã xóa khỏi DB
        # Nhưng cần log để biết
        pass
    
    # 3. Xóa dữ liệu realtime
    try:
        get_db_ref(f"users/{uid}").delete()
        logger.info(f"Deleted user {uid} from Firebase RTDB")
    except Exception as e:
        logger.warning(f"Error deleting from Firebase RTDB: {e}")
    
    return {"message": f"User {uid} đã bị xóa khỏi hệ thống"}

@router.patch("/users/{uid}/admin")
def set_user_admin(
    uid: str,
    is_admin: bool,
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Set hoặc gỡ quyền admin cho user"""
    try:
        firebase_auth.set_custom_user_claims(uid, {"admin": is_admin})
        logger.info(f"Set admin={is_admin} for user {uid}")
    except Exception as e:
        logger.error(f"Error setting claims: {e}")
        raise HTTPException(500, detail="Failed to update Firebase claims")
    
    return {"message": f"Admin status set to {is_admin}"}

# ====================== DEVICES MANAGEMENT ======================
@router.get("/devices")
def get_all_devices(
    admin=Depends(get_current_admin), 
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0)
):
    """Lấy danh sách devices từ PostgreSQL và Firebase"""
    try:
        logger.info("Fetching all devices")
        devices = db.query(models.Device).offset(offset).limit(limit).all()
        logger.info(f"Found {len(devices)} devices from PostgreSQL")
        
        result = []
        for device in devices:
            # Lấy thông tin từ PostgreSQL (dùng đúng tên trường)
            device_uid = device.device_uid
            device_name = device.device_name or f"Device {device_uid}"  # device_name là trường có sẵn
            device_code = device.device_code if hasattr(device, 'device_code') else None
            owner_uid = device.owner_uid if hasattr(device, 'owner_uid') else None
            
            # Kiểm tra trạng thái từ Firebase
            device_status = "offline"
            try:
                firebase_device_ref = get_db_ref(f"devices/{device_uid}")
                firebase_device_data = firebase_device_ref.get()
                
                if firebase_device_data:
                    # Lấy tên từ Firebase nếu có (ưu tiên hơn)
                    if firebase_device_data.get('name'):
                        device_name = firebase_device_data['name']
                    elif firebase_device_data.get('info', {}).get('name'):
                        device_name = firebase_device_data['info']['name']
                    
                    # Kiểm tra online/offline
                    if firebase_device_data.get('health_data', {}).get('latest'):
                        device_status = "online"
            except Exception as e:
                logger.warning(f"Could not fetch Firebase data for {device_uid}: {e}")
            
            # Đếm số thành viên
            member_count = 1  # Owner
            if hasattr(models, 'DeviceMember'):
                try:
                    member_count += db.query(models.DeviceMember).filter(
                        models.DeviceMember.device_id == device.id
                    ).count()
                except:
                    pass
            
            result.append({
                "id": device.id,
                "device_uid": device_uid,
                "name": device_name,
                "type": device_code,  # Dùng device_code làm type
                "status": device_status,
                "owner_uid": owner_uid,
                "created_at": device.created_at.isoformat() if hasattr(device, 'created_at') and device.created_at else None,
                "member_count": member_count
            })
        
        return result
    except Exception as e:
        logger.error(f"Error fetching devices: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/devices/{device_uid}")
def delete_device(
    device_uid: str, 
    admin=Depends(get_current_admin), 
    db: Session = Depends(get_db)
):
    """Xóa device khỏi hệ thống"""
    device = db.query(models.Device).filter(
        models.Device.device_uid == device_uid
    ).first()
    
    if not device:
        raise HTTPException(404, detail="Device not found")

    # Xóa các member relationships
    if hasattr(models, 'DeviceMember'):
        db.query(models.DeviceMember).filter(models.DeviceMember.device_id == device.id).delete()
    
    # Xóa health data
    if hasattr(models, 'HealthData'):
        db.query(models.HealthData).filter(models.HealthData.device_id == device.id).delete()
    
    # Xóa device
    db.delete(device)
    db.commit()

    # Xóa Realtime Database
    try:
        get_db_ref(f"devices/{device_uid}").delete()
    except Exception as e:
        logger.error(f"Error deleting from Firebase RTDB: {e}")
    
    return {"message": f"Device {device_uid} đã bị xóa toàn bộ"}

@router.post("/devices")
def create_device(
    device_data: dict,
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Tạo device mới"""
    device_uid = device_data.get("device_uid")
    device_name = device_data.get("name", f"Device {device_uid}")
    device_code = device_data.get("code", device_uid)
    owner_uid = device_data.get("owner_uid", admin["uid"])
    
    # Kiểm tra device_uid đã tồn tại
    existing = db.query(models.Device).filter(
        models.Device.device_uid == device_uid
    ).first()
    
    if existing:
        raise HTTPException(400, detail="Device UID already exists")
    
    # Tạo device mới
    new_device = models.Device(
        device_uid=device_uid,
        device_name=device_name,
        device_code=device_code,
        owner_uid=owner_uid,
        created_at=datetime.utcnow()
    )
    
    db.add(new_device)
    db.commit()
    db.refresh(new_device)
    
    # Tạo cấu trúc trong Firebase Realtime Database
    try:
        device_ref = get_db_ref(f"devices/{device_uid}")
        device_ref.set({
            "name": device_name,
            "code": device_code,
            "owner": owner_uid,
            "created_at": datetime.utcnow().isoformat(),
            "health_data": {"latest": {}},
            "alert_history": {}
        })
    except Exception as e:
        logger.error(f"Error creating Firebase structure: {e}")
    
    return {"message": "Device created successfully", "device": new_device}