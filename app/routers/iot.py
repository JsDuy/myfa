from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Device, HealthData
from app.services.alert_service import analyze_and_create_alert
from app.services.realtime_service import push_latest_health
from app.schemas.iot import EspHealthPayload
from app.services.health_pipeline import clean_health_data
from datetime import datetime
from app.services.seq_stats_service import update_seq_stats
from fastapi import Header
from sqlalchemy.exc import IntegrityError
import secrets

router = APIRouter(prefix="/iot", tags=["IoT"])


@router.post("/push")
def esp_push_data(
    payload: EspHealthPayload,
    x_api_key: str = Header(None),  # 👈 cho phép null (quan trọng)
    db: Session = Depends(get_db)
):
    print("👉 Incoming device_code:", payload.device_code)

    # 1. Tìm device
    device = db.query(Device).filter(
        Device.device_code == payload.device_code
    ).first()

    # 2. Nếu chưa có → tạo + trả 403
    if not device:
        print("⚠️ Auto create device:", payload.device_code)

        try:
            new_device = Device(
                device_code=payload.device_code,
                api_key=None,  # 👈 chưa có key
                owner_uid=None
            )
            db.add(new_device)
            db.commit()

        except IntegrityError:
            db.rollback()

        raise HTTPException(
            status_code=403,
            detail="Device chưa đăng ký. Hãy gọi /iot/register"
        )

    # 3. Nếu device chưa có API key → bắt buộc register
    if not device.api_key:
        raise HTTPException(
            status_code=403,
            detail="Device chưa có API key. Hãy gọi /iot/register"
        )

    # 4. Check API key
    if device.api_key != x_api_key:
        raise HTTPException(
            status_code=403,
            detail="API key không đúng"
        )

    # 5. Check owner
    # if device.owner_uid is None:
    #     raise HTTPException(
    #         status_code=403,
    #         detail="Device chưa có owner"
    #     )

    try:
    # 1️⃣ update seq trước
        update_seq_stats(db, device.id, payload.seq)

    # 2️⃣ clean data
        clean = clean_health_data(
            device.id,
            payload.dict(by_alias=True)
        )

    # 3️⃣ tạo health object
        health = HealthData(
            device_id=device.id,
            seq=payload.seq,
            heart_rate=clean["heart_rate"],
            spo2=clean["spo2"],
            temperature=(
                clean["temperature"]
                if clean["temperature"] is not None
                else payload.temperature
            ),
            gas_level=payload.gas_level,
            humidity=payload.humidity,
            blood_pressure=payload.blood_pressure,
            sent_at=(
                payload.sent_at.replace(tzinfo=None)
                if payload.sent_at
                else None
            ),
            measured_at=(
                payload.measured_at.replace(tzinfo=None)
                if payload.measured_at
                else datetime.utcnow()
        ),
            is_offline=payload.is_offline
        )

        # 4️⃣ add vào DB
        db.add(health)

        # Tạo alert nếu cần
        analyze_and_create_alert(
            db=db,
            device_id=device.id,
            heart_rate=clean["heart_rate"],
            spo2=clean["spo2"],
            temperature=clean["temperature"],
            humidity=payload.humidity,
            blood_pressure=payload.blood_pressure
        )

        # Commit toàn bộ thay đổi
        db.commit()

        # Push realtime lên Firebase (nếu device đã có device_uid)
        if device.device_uid:
            push_latest_health(
                device_uid=device.device_uid,
                data={
                    "heartRate": clean["heart_rate"],
                    "spo2": clean["spo2"],
                    "temperature": (
                        clean["temperature"]
                        if clean["temperature"] is not None
                        else payload.temperature
                    ),
                    "gas": payload.gas_level or 0,
                    "humidity": payload.humidity or 0,
                    "bloodPressure": payload.blood_pressure or "0/0"
                }
            )

        return {"status": "ok"}

    except Exception as e:
        db.rollback()
        print(f"❌ Lỗi khi xử lý /iot/push: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Lỗi server nội bộ khi xử lý dữ liệu thiết bị: {str(e)}"
        )

@router.post("/register")
def esp_register_device(payload: dict, db: Session = Depends(get_db)):
    device_code = payload.get("device_code")

    if not device_code:
        raise HTTPException(400, "Thiếu device_code")

    device = db.query(Device).filter(
        Device.device_code == device_code
    ).first()

    # Nếu đã tồn tại nhưng chưa có key → cấp key
    if device:
        if not device.api_key:
            device.api_key = secrets.token_hex(32)
            db.commit()

        return {
            "status": "exists",
            "api_key": device.api_key
        }

    # Nếu chưa có → tạo mới
    api_key = secrets.token_hex(32)

    new_device = Device(
        device_code=device_code,
        api_key=api_key,
        owner_uid=None
    )

    db.add(new_device)
    db.commit()

    return {
        "status": "registered",
        "api_key": api_key
    }