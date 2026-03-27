from fastapi import HTTPException
from app.models.device_member import DeviceMember

def check_device_permission(db, device, user_uid):
    if device.owner_uid == user_uid:
        return True

    member = db.query(DeviceMember).filter_by(
        device_id=device.id,
        user_uid=user_uid
    ).first()

    if not member:
        raise HTTPException(status_code=403, detail="No permission")