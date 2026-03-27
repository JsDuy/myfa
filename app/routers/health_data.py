from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app import models
from app.schemas.health_data import HealthDataCreate
from app.services.alert_service import analyze_and_create_alert
from app.services.realtime_service import push_latest_health
from app.auth.auth import get_current_user
from app.models.health_data import HealthData
from app.schemas.health_data import HealthDataResponse
from app.services.health_pipeline import clean_health_data
from datetime import datetime, timezone
from app.services.seq_monitor import check_seq
from typing import Optional
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health-data", tags=["Health Data"])



@router.post("/")
def create_health_data(
    data: HealthDataCreate,
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # 1️⃣ Tìm device bằng device_uid
    device = (
        db.query(models.Device)
        .filter(models.Device.device_uid == data.device_uid)
        .first()
    )

    if not device:
        raise HTTPException(status_code=404, detail="Device not registered")


    clean = clean_health_data(
    device.id,
    data.dict()
    )
    if data.seq is not None:
        check_seq(device.id, data.seq)
    # 2️⃣ Lưu PostgreSQL
    health = models.HealthData(
    device_id=device.id,
    seq=data.seq,               
    heart_rate=clean["heart_rate"],
    spo2=clean["spo2"],
    temperature=clean["temperature"],
    gas_level=data.gas_level,
    humidity=data.humidity,
    blood_pressure=data.blood_pressure,
    measured_at=(
        data.measured_at.replace(tzinfo=None)
        if data.measured_at
        else datetime.utcnow()
    ),
    is_offline=data.is_offline
    )

    db.add(health)
    db.commit()
    db.refresh(health)

    # 3️⃣ Alert
    analyze_and_create_alert(
    db=db,
    device_id=device.id,
    heart_rate=clean["heart_rate"],
    spo2=clean["spo2"],
    temperature=clean["temperature"],
    humidity=data.humidity,
    blood_pressure=data.blood_pressure
)
    

    # 4️⃣ Push realtime Firebase
    push_latest_health(
    device_uid=device.device_uid,
    data={
        "heartRate": clean["heart_rate"],
        "spo2": clean["spo2"],
        "temperature": clean["temperature"],
        "gas": data.gas_level or 0,
        "humidity": data.humidity or 0,
        "bloodPressure": data.blood_pressure or "0/0"
    }
)

    return {"status": "ok"}


@router.get(
    "/by-uid/{device_uid}",
    response_model=list[HealthDataResponse]
)
def get_history_by_uid(
    device_uid: str,
    start: Optional[datetime] = Query(None, description="Thời gian bắt đầu (ISO format)"),
    end: Optional[datetime] = Query(None, description="Thời gian kết thúc (ISO format)"),
    limit: int = Query(100, ge=1, le=1000, description="Số lượng bản ghi tối đa (mặc định 100)"),
    skip: int = Query(0, ge=0, description="Số bản ghi bỏ qua (phân trang)"),
    export: bool = Query(False, description="Chế độ export: lấy toàn bộ dữ liệu"),
    user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Lấy lịch sử dữ liệu của thiết bị
    
    - **device_uid**: Mã định danh thiết bị
    - **start**: Lọc từ thời gian này (tùy chọn)
    - **end**: Lọc đến thời gian này (tùy chọn)
    - **limit**: Số lượng bản ghi trả về (1-1000, mặc định 100) - chỉ áp dụng khi export=False
    - **skip**: Bỏ qua N bản ghi đầu (dùng cho phân trang)
    - **export**: Nếu True, trả về toàn bộ dữ liệu (bỏ qua limit)
    """
    # Tìm device
    device = (
        db.query(models.Device)
        .filter(models.Device.device_uid == device_uid)
        .first()
    )
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    # Kiểm tra quyền
    if device.owner_uid != user["uid"]:
        member = db.query(models.DeviceMember).filter_by(
            device_id=device.id,
            user_uid=user["uid"]
        ).first()
        if not member:
            raise HTTPException(status_code=403, detail="Not authorized")

    # Xây dựng query
    query = db.query(HealthData).filter(HealthData.device_id == device.id)
    
    # Lọc theo thời gian
    if start:
        query = query.filter(HealthData.measured_at >= start)
        logger.info(f"Filter by start: {start}")
    if end:
        query = query.filter(HealthData.measured_at <= end)
        logger.info(f"Filter by end: {end}")
    
    # Sắp xếp giảm dần
    query = query.order_by(HealthData.measured_at.desc())
    
    # Nếu là chế độ export, lấy toàn bộ không giới hạn
    if export:
        result = query.all()
        logger.info(f"EXPORT: Returning {len(result)} records (all data)")
        return result
    
    # Nếu không, áp dụng phân trang
    total = query.count()
    logger.info(f"Total records matching filters: {total}")
    
    result = query.offset(skip).limit(limit).all()
    logger.info(f"Returning {len(result)} records (skip={skip}, limit={limit})")
    
    return result