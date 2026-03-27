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
from pydantic import BaseModel
from typing import Optional
import logging

class DeviceUpdateRequest(BaseModel):
    name: Optional[str] = None
    type: Optional[str] = None
    status: Optional[str] = None
    device_name: Optional[str] = None
    device_code: Optional[str] = None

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
    
@router.get("/users/{uid}")
def get_user_detail(
        uid: str,
        admin=Depends(get_current_admin),
        db: Session = Depends(get_db)
):
    """Lấy thông tin chi tiết của một user"""
    try:
        logger.info(f"Fetching user detail: {uid}")
        
        # Tìm user trong PostgreSQL
        user = db.query(models.User).filter(models.User.uid == uid).first()
        
        if not user:
            raise HTTPException(404, detail="User not found")
        
        # Lấy thông tin từ Firebase Auth claims
        is_admin = False
        try:
            firebase_user = firebase_auth.get_user(user.uid)
            claims = firebase_user.custom_claims or {}
            is_admin = claims.get("admin", False)
        except Exception as e:
            logger.warning(f"Could not fetch Firebase Auth for {user.uid}: {e}")
        
        # Lấy thống kê devices
        owned_devices_count = db.query(models.Device).filter(
            models.Device.owner_uid == uid
        ).count()
        
        member_devices_count = 0
        if hasattr(models, 'DeviceMember'):
            member_devices_count = db.query(models.DeviceMember).filter(
                models.DeviceMember.user_uid == uid
            ).count()
        
        # Lấy thông tin từ Firebase RTDB (nếu có)
        firebase_profile = None
        try:
            from app.core.firebase import get_db_ref
            profile_ref = get_db_ref(f"users/{uid}/profile")
            firebase_profile = profile_ref.get()
        except Exception as e:
            logger.warning(f"Could not fetch Firebase profile: {e}")
        
        return {
            "uid": user.uid,
            "email": user.email,
            "display_name": firebase_profile.get('name') if firebase_profile else None,
            "is_admin": is_admin,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "stats": {
                "owned_devices": owned_devices_count,
                "shared_devices": member_devices_count,
                "total_devices": owned_devices_count + member_devices_count
            },
            "firebase_profile": firebase_profile
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching user detail: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================== USER DEVICE MANAGEMENT ======================

@router.get("/users/{uid}/devices")
def get_user_devices(
    uid: str,
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Lấy danh sách devices mà user có quyền truy cập"""
    try:
        # Devices user là owner
        owned_devices = db.query(models.Device).filter(
            models.Device.owner_uid == uid
        ).all()
        
        # Devices user là member
        member_devices = db.query(models.Device).join(
            models.DeviceMember,
            models.DeviceMember.device_id == models.Device.id
        ).filter(
            models.DeviceMember.user_uid == uid
        ).all()
        
        # Kết hợp và loại trùng
        all_devices = {d.device_uid: d for d in owned_devices + member_devices}
        
        result = []
        for device in all_devices.values():
            # Xác định role của user với device này
            role = "owner" if device.owner_uid == uid else None
            
            if role != "owner":
                # Tìm role trong device_member
                member = db.query(models.DeviceMember).filter(
                    models.DeviceMember.device_id == device.id,
                    models.DeviceMember.user_uid == uid
                ).first()
                if member:
                    role = member.role
            
            result.append({
                "device_uid": device.device_uid,
                "device_name": device.device_name or f"Device {device.device_uid}",
                "role": role or "viewer",
                "owner_uid": device.owner_uid,
                "created_at": device.created_at.isoformat() if device.created_at else None
            })
        
        return result
    except Exception as e:
        logger.error(f"Error getting user devices: {e}")
        raise HTTPException(500, detail=str(e))


@router.post("/users/{uid}/devices/{device_uid}")
def grant_device_access(
    uid: str,
    device_uid: str,
    role: str = Query("viewer", enum=["viewer", "editor"]),
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Cấp quyền truy cập device cho user (chỉ viewer/editor, không phải owner)"""
    try:
        # Tìm device
        device = db.query(models.Device).filter(
            models.Device.device_uid == device_uid
        ).first()
        
        if not device:
            raise HTTPException(404, detail="Device not found")
        
        # Kiểm tra user có tồn tại không
        user = db.query(models.User).filter(models.User.uid == uid).first()
        if not user:
            raise HTTPException(404, detail="User not found")
        
        # Kiểm tra user đã là owner chưa
        if device.owner_uid == uid:
            raise HTTPException(400, detail="User is already the owner of this device")
        
        # Kiểm tra đã có quyền chưa
        existing = db.query(models.DeviceMember).filter(
            models.DeviceMember.device_id == device.id,
            models.DeviceMember.user_uid == uid
        ).first()
        
        if existing:
            # Cập nhật role
            existing.role = role
            existing.updated_at = datetime.utcnow()
            db.commit()
            message = f"Updated role to {role}"
        else:
            # Thêm mới
            new_member = models.DeviceMember(
                device_id=device.id,
                user_uid=uid,
                role=role,
                created_at=datetime.utcnow()
            )
            db.add(new_member)
            db.commit()
            message = f"Granted {role} access"
        
        # Cập nhật Firebase RTDB
        try:
            from app.core.firebase import get_db_ref
            user_device_ref = get_db_ref(f"users/{uid}/devices/{device_uid}")
            user_device_ref.set({
                "nickname": device.device_name or device_uid,
                "role": role,
                "createdAt": datetime.utcnow().isoformat()
            })
        except Exception as e:
            logger.error(f"Error updating Firebase: {e}")
        
        return {
            "message": message,
            "user_uid": uid,
            "device_uid": device_uid,
            "role": role
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error granting device access: {e}")
        db.rollback()
        raise HTTPException(500, detail=str(e))


@router.delete("/users/{uid}/devices/{device_uid}")
def revoke_device_access(
    uid: str,
    device_uid: str,
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Gỡ quyền truy cập device của user"""
    try:
        # Tìm device
        device = db.query(models.Device).filter(
            models.Device.device_uid == device_uid
        ).first()
        
        if not device:
            raise HTTPException(404, detail="Device not found")
        
        # Kiểm tra user có phải owner không
        if device.owner_uid == uid:
            raise HTTPException(400, detail="Cannot revoke owner's access")
        
        # Tìm và xóa member
        member = db.query(models.DeviceMember).filter(
            models.DeviceMember.device_id == device.id,
            models.DeviceMember.user_uid == uid
        ).first()
        
        if not member:
            raise HTTPException(404, detail="User does not have access to this device")
        
        db.delete(member)
        db.commit()
        
        # Xóa Firebase RTDB
        try:
            from app.core.firebase import get_db_ref
            get_db_ref(f"users/{uid}/devices/{device_uid}").delete()
        except Exception as e:
            logger.error(f"Error deleting from Firebase: {e}")
        
        return {
            "message": f"Revoked access to device {device_uid} for user {uid}",
            "user_uid": uid,
            "device_uid": device_uid
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error revoking device access: {e}")
        db.rollback()
        raise HTTPException(500, detail=str(e))


@router.put("/users/{uid}/devices/{device_uid}")
def update_device_role(
    uid: str,
    device_uid: str,
    role: str = Query(..., enum=["viewer", "editor"]),
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Cập nhật role của user trên device (chỉ viewer/editor)"""
    try:
        device = db.query(models.Device).filter(
            models.Device.device_uid == device_uid
        ).first()
        
        if not device:
            raise HTTPException(404, detail="Device not found")
        
        if device.owner_uid == uid:
            raise HTTPException(400, detail="Cannot change role of device owner")
        
        member = db.query(models.DeviceMember).filter(
            models.DeviceMember.device_id == device.id,
            models.DeviceMember.user_uid == uid
        ).first()
        
        if not member:
            raise HTTPException(404, detail="User does not have access to this device")
        
        member.role = role
        member.updated_at = datetime.utcnow()
        db.commit()
        
        # Cập nhật Firebase
        try:
            from app.core.firebase import get_db_ref
            get_db_ref(f"users/{uid}/devices/{device_uid}").update({"role": role})
        except Exception as e:
            logger.error(f"Error updating Firebase: {e}")
        
        return {
            "message": f"Updated role to {role}",
            "user_uid": uid,
            "device_uid": device_uid,
            "role": role
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating device role: {e}")
        db.rollback()
        raise HTTPException(500, detail=str(e))

@router.delete("/users/{uid}")
def delete_user(
    uid: str, 
    admin=Depends(get_current_admin), 
    db: Session = Depends(get_db)
):
    """Xóa user khỏi hệ thống hoàn toàn (PostgreSQL + Firebase Auth + RTDB + Devices)"""
    import traceback
    
    try:
        logger.info(f"=" * 50)
        logger.info(f"Starting delete user: {uid}")
        
        # Không cho xóa chính mình
        if uid == admin["uid"]:
            raise HTTPException(400, detail="Không thể xóa tài khoản admin đang đăng nhập")
        
        # 1. Tìm user trong PostgreSQL
        user = db.query(models.User).filter(models.User.uid == uid).first()
        
        if not user:
            logger.warning(f"User {uid} not found in PostgreSQL")
        else:
            logger.info(f"Found user: {user.uid}, email: {user.email}")
            
            # 2. Tìm tất cả devices mà user là owner
            devices = db.query(models.Device).filter(
                models.Device.owner_uid == uid
            ).all()
            
            logger.info(f"User owns {len(devices)} devices")
            
            # 3. Xóa từng device và dữ liệu liên quan
            for device in devices:
                device_id = device.id
                device_uid = device.device_uid
                logger.info(f"Processing device: {device_uid} (id={device_id})")
                
                # Xóa device_stats
                if hasattr(models, 'DeviceStats'):
                    try:
                        deleted = db.query(models.DeviceStats).filter(
                            models.DeviceStats.device_id == device_id
                        ).delete()
                        logger.info(f"  Deleted {deleted} records from DeviceStats")
                    except Exception as e:
                        logger.error(f"  Error deleting DeviceStats: {e}")
                
                # Xóa health_data
                if hasattr(models, 'HealthData'):
                    try:
                        deleted = db.query(models.HealthData).filter(
                            models.HealthData.device_id == device_id
                        ).delete()
                        logger.info(f"  Deleted {deleted} records from HealthData")
                    except Exception as e:
                        logger.error(f"  Error deleting HealthData: {e}")
                
                # Xóa alerts
                if hasattr(models, 'Alert'):
                    try:
                        deleted = db.query(models.Alert).filter(
                            models.Alert.device_id == device_id
                        ).delete()
                        logger.info(f"  Deleted {deleted} records from Alert")
                    except Exception as e:
                        logger.error(f"  Error deleting Alert: {e}")
                
                # Xóa health_data_agg
                if hasattr(models, 'HealthDataAgg'):
                    try:
                        deleted = db.query(models.HealthDataAgg).filter(
                            models.HealthDataAgg.device_id == device_id
                        ).delete()
                        logger.info(f"  Deleted {deleted} records from HealthDataAgg")
                    except Exception as e:
                        logger.error(f"  Error deleting HealthDataAgg: {e}")
                
                # Xóa device_members
                if hasattr(models, 'DeviceMember'):
                    try:
                        deleted = db.query(models.DeviceMember).filter(
                            models.DeviceMember.device_id == device_id
                        ).delete()
                        logger.info(f"  Deleted {deleted} records from DeviceMember")
                    except Exception as e:
                        logger.error(f"  Error deleting DeviceMember: {e}")
                
                # Xóa device
                db.delete(device)
                logger.info(f"  Deleted device {device_uid} from PostgreSQL")
                
                # Xóa device trên Firebase RTDB
                try:
                    get_db_ref(f"devices/{device_uid}").delete()
                    logger.info(f"  Deleted devices/{device_uid} from Firebase RTDB")
                except Exception as e:
                    logger.error(f"  Error deleting device from Firebase: {e}")
            
            # 4. Xóa user members (nếu user là member của devices khác)
            if hasattr(models, 'DeviceMember'):
                try:
                    deleted_members = db.query(models.DeviceMember).filter(
                        models.DeviceMember.user_uid == uid
                    ).delete()
                    logger.info(f"Deleted {deleted_members} device member records")
                except Exception as e:
                    logger.error(f"Error deleting device members: {e}")
            
            # 5. Xóa user
            db.delete(user)
            db.commit()
            logger.info(f"Deleted user {uid} from PostgreSQL")
        
        # 6. Xóa trên Firebase Authentication
        try:
            firebase_auth.delete_user(uid)
            logger.info(f"Deleted user {uid} from Firebase Auth")
        except Exception as e:
            logger.error(f"Error deleting from Firebase Auth: {e}")
            # Nếu user không tồn tại trên Firebase Auth, vẫn tiếp tục
        
        # 7. Xóa dữ liệu trên Firebase Realtime Database
        try:
            # Xóa node user chính
            get_db_ref(f"users/{uid}").delete()
            logger.info(f"Deleted user {uid} from Firebase RTDB")
            
            # Xóa các tham chiếu trong email_to_uid (nếu có)
            email_ref = get_db_ref("email_to_uid")
            if email_ref.get():
                all_emails = email_ref.get() or {}
                for email, user_uid in all_emails.items():
                    if user_uid == uid:
                        get_db_ref(f"email_to_uid/{email}").delete()
                        logger.info(f"Deleted email mapping for {email}")
                        
        except Exception as e:
            logger.error(f"Error deleting from Firebase RTDB: {e}")
        
        logger.info(f"✅ Successfully deleted user {uid}")
        logger.info(f"=" * 50)
        
        return {
            "message": f"User {uid} đã bị xóa hoàn toàn khỏi hệ thống",
            "deleted_uid": uid,
            "deleted_devices_count": len(devices) if user else 0
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error: {traceback.format_exc()}")
        db.rollback()
        raise HTTPException(500, detail=f"Error deleting user: {str(e)}")
@router.post("/users/sync-from-firebase")
def sync_users_from_firebase(
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Đồng bộ users từ Firebase Auth sang PostgreSQL
    Tạo user trong PostgreSQL nếu chưa có
    """
    try:
        # Lấy tất cả users từ Firebase Auth
        firebase_users = firebase_auth.list_users().iterate_all()
        
        synced_count = 0
        failed_count = 0
        
        for firebase_user in firebase_users:
            uid = firebase_user.uid
            email = firebase_user.email
            
            # Kiểm tra user đã tồn tại trong PostgreSQL chưa
            existing = db.query(models.User).filter(models.User.uid == uid).first()
            
            if not existing:
                # Tạo user mới
                new_user = models.User(
                    uid=uid,
                    email=email,
                    created_at=datetime.utcnow()
                )
                db.add(new_user)
                synced_count += 1
                logger.info(f"Synced user: {uid} - {email}")
            else:
                # Cập nhật email nếu thay đổi
                if existing.email != email:
                    existing.email = email
                    db.commit()
                    logger.info(f"Updated user: {uid}")
        
        db.commit()
        
        return {
            "message": f"Synced {synced_count} users, failed {failed_count}",
            "synced": synced_count,
            "failed": failed_count
        }
        
    except Exception as e:
        logger.error(f"Error syncing users: {e}")
        db.rollback()
        raise HTTPException(500, detail=str(e))


@router.delete("/users/{uid}/force")
def force_delete_user(
    uid: str,
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Force xóa user khỏi tất cả hệ thống (kể cả user không có trong PostgreSQL)
    """
    import traceback
    
    try:
        logger.info(f"Force deleting user: {uid}")
        
        # 1. Xóa trên PostgreSQL nếu có
        user = db.query(models.User).filter(models.User.uid == uid).first()
        if user:
            # Xóa devices và dữ liệu liên quan
            devices = db.query(models.Device).filter(
                models.Device.owner_uid == uid
            ).all()
            
            for device in devices:
                # Xóa device_stats
                if hasattr(models, 'DeviceStats'):
                    db.query(models.DeviceStats).filter(
                        models.DeviceStats.device_id == device.id
                    ).delete()
                
                # Xóa health_data
                if hasattr(models, 'HealthData'):
                    db.query(models.HealthData).filter(
                        models.HealthData.device_id == device.id
                    ).delete()
                
                # Xóa device_members
                if hasattr(models, 'DeviceMember'):
                    db.query(models.DeviceMember).filter(
                        models.DeviceMember.device_id == device.id
                    ).delete()
                
                # Xóa device
                db.delete(device)
                logger.info(f"Deleted device: {device.device_uid}")
            
            # Xóa user members
            if hasattr(models, 'DeviceMember'):
                db.query(models.DeviceMember).filter(
                    models.DeviceMember.user_uid == uid
                ).delete()
            
            # Xóa user
            db.delete(user)
            db.commit()
            logger.info(f"Deleted user from PostgreSQL: {uid}")
        
        # 2. Xóa trên Firebase Authentication
        try:
            firebase_auth.delete_user(uid)
            logger.info(f"Deleted user from Firebase Auth: {uid}")
        except Exception as e:
            logger.warning(f"User not found in Firebase Auth: {e}")
        
        # 3. Xóa trên Firebase Realtime Database
        try:
            # Xóa node user
            get_db_ref(f"users/{uid}").delete()
            logger.info(f"Deleted user from Firebase RTDB: {uid}")
            
            # Xóa email_to_uid mapping
            email_ref = get_db_ref("email_to_uid")
            all_emails = email_ref.get() or {}
            for email, user_uid in all_emails.items():
                if user_uid == uid:
                    get_db_ref(f"email_to_uid/{email}").delete()
                    logger.info(f"Deleted email mapping: {email}")
        except Exception as e:
            logger.error(f"Error deleting from Firebase RTDB: {e}")
        
        return {
            "message": f"User {uid} force deleted from all systems",
            "uid": uid
        }
        
    except Exception as e:
        logger.error(f"Error force deleting user: {traceback.format_exc()}")
        db.rollback()
        raise HTTPException(500, detail=str(e))
@router.put("/devices/{device_uid}")
def update_device(
    device_uid: str,
    update_data: DeviceUpdateRequest,
    admin=Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Cập nhật thông tin device"""
    logger.info(f"Updating device: {device_uid}")
    
    # Tìm device trong PostgreSQL
    device = db.query(models.Device).filter(
        models.Device.device_uid == device_uid
    ).first()
    
    if not device:
        raise HTTPException(404, detail="Device not found")
    
    # Cập nhật các trường trong PostgreSQL
    if update_data.name is not None:
        device.device_name = update_data.name
    if update_data.device_name is not None:
        device.device_name = update_data.device_name
    if update_data.type is not None:
        device.device_code = update_data.type
    if update_data.device_code is not None:
        device.device_code = update_data.device_code
    
    db.commit()
    db.refresh(device)
    
    # Cập nhật Firebase Realtime Database
    try:
        device_ref = get_db_ref(f"devices/{device_uid}")
        firebase_data = device_ref.get() or {}
        
        # Cập nhật tên device trong Firebase
        if update_data.name is not None or update_data.device_name is not None:
            new_name = update_data.name or update_data.device_name
            device_ref.update({"name": new_name})
        
        # Cập nhật code/type
        if update_data.type is not None or update_data.device_code is not None:
            new_code = update_data.type or update_data.device_code
            device_ref.update({"code": new_code})
        
        # Cập nhật status nếu có
        if update_data.status is not None:
            device_ref.update({"status": update_data.status})
            
        logger.info(f"Updated Firebase for device {device_uid}")
    except Exception as e:
        logger.error(f"Error updating Firebase: {e}")
        # Không throw lỗi vì đã update thành công trong PostgreSQL
    
    # Trả về thông tin device đã cập nhật
    return {
        "message": "Device updated successfully",
        "device": {
            "id": device.id,
            "device_uid": device.device_uid,
            "name": device.device_name,
            "type": device.device_code,
            "owner_uid": device.owner_uid,
            "created_at": device.created_at.isoformat() if device.created_at else None
        }
    }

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
    """Xóa device khỏi hệ thống hoàn toàn"""
    import traceback
    
    try:
        logger.info(f"=" * 50)
        logger.info(f"Starting delete device: {device_uid}")
        
        # Tìm device
        device = db.query(models.Device).filter(
            models.Device.device_uid == device_uid
        ).first()
        
        if not device:
            raise HTTPException(404, detail="Device not found")
        
        device_id = device.id
        logger.info(f"Found device: id={device_id}, uid={device.device_uid}")
        
        # ===== XÓA TẤT CẢ DỮ LIỆU LIÊN QUAN =====
        
        # 1. Xóa device_stats (QUAN TRỌNG - ĐÃ CÓ MODEL)
        try:
            deleted = db.query(models.DeviceStats).filter(
                models.DeviceStats.device_id == device_id
            ).delete()
            logger.info(f"✅ Deleted {deleted} records from DeviceStats")
        except Exception as e:
            logger.error(f"Error deleting DeviceStats: {e}")
            logger.error(traceback.format_exc())
        
        # 2. Xóa device_members
        try:
            deleted = db.query(models.DeviceMember).filter(
                models.DeviceMember.device_id == device_id
            ).delete()
            logger.info(f"✅ Deleted {deleted} records from DeviceMember")
        except Exception as e:
            logger.error(f"Error deleting DeviceMember: {e}")
        
        # 3. Xóa health_data
        try:
            deleted = db.query(models.HealthData).filter(
                models.HealthData.device_id == device_id
            ).delete()
            logger.info(f"✅ Deleted {deleted} records from HealthData")
        except Exception as e:
            logger.error(f"Error deleting HealthData: {e}")
        
        # 4. Xóa alerts (nếu có)
        if hasattr(models, 'Alert'):
            try:
                deleted = db.query(models.Alert).filter(
                    models.Alert.device_id == device_id
                ).delete()
                logger.info(f"✅ Deleted {deleted} records from Alert")
            except Exception as e:
                logger.error(f"Error deleting Alert: {e}")
        
        # 5. Xóa health_data_agg (nếu có)
        if hasattr(models, 'HealthDataAgg'):
            try:
                deleted = db.query(models.HealthDataAgg).filter(
                    models.HealthDataAgg.device_id == device_id
                ).delete()
                logger.info(f"✅ Deleted {deleted} records from HealthDataAgg")
            except Exception as e:
                logger.error(f"Error deleting HealthDataAgg: {e}")
        
        # 6. Commit xóa tất cả dữ liệu liên quan
        db.commit()
        logger.info("Committed all related data deletions")
        
        # 7. Xóa device
        db.delete(device)
        db.commit()
        logger.info(f"✅ Deleted device {device_uid} from PostgreSQL")
        
        # 8. Xóa Firebase
        try:
            from app.core.firebase import get_db_ref
            
            # Xóa device node
            get_db_ref(f"devices/{device_uid}").delete()
            logger.info(f"✅ Deleted devices/{device_uid} from Firebase")
            
            # Xóa tham chiếu trong user
            users_ref = get_db_ref("users")
            all_users = users_ref.get() or {}
            for user_uid in all_users.keys():
                ref = get_db_ref(f"users/{user_uid}/devices/{device_uid}")
                if ref.get() is not None:
                    ref.delete()
                    logger.info(f"✅ Deleted device reference for user {user_uid}")
        except Exception as e:
            logger.error(f"Firebase error: {e}")
        
        return {
            "message": f"Device {device_uid} deleted successfully",
            "device_id": device_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error: {traceback.format_exc()}")
        db.rollback()
        raise HTTPException(500, detail=f"Error: {str(e)}")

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