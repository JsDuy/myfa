from fastapi import HTTPException

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.device_stats import DeviceStats
from app.auth.auth import get_current_user
from app.models.device import Device
from app.utils.permission import check_device_permission

router = APIRouter(prefix="/device-stats", tags=["Device Stats"])

@router.get("/{device_id}")
def get_device_stats(
    device_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(404)

    # ✅ THÊM DÒNG NÀY
    check_device_permission(db, device, user["uid"])

    stats = db.query(DeviceStats).filter(
        DeviceStats.device_id == device_id
    ).first()

    if not stats:
        return {"message": "no stats"}

    loss_rate = 0
    if stats.total_packets > 0:
        total_expected = stats.total_packets + stats.missing_packets

        loss_rate = 0
        if total_expected > 0:
            loss_rate = stats.missing_packets / total_expected

    return {
        "device_id": device_id,
        "total_packets": stats.total_packets,
        "missing_packets": stats.missing_packets,
        "duplicate_packets": stats.duplicate_packets,
        "loss_rate": loss_rate
    }