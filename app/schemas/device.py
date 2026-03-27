# app/schemas/device.py
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class DeviceRegisterRequest(BaseModel):
    device_code: str      # ESP32_01
    device_uid: str       # D0123
    device_name: str

class Device(BaseModel):
    id: int
    device_code: str
    device_uid: str | None
    device_name: str | None

    class Config:
        from_attributes = True

# ===== THÊM CÁC SCHEMA MỚI CHO ADMIN =====
class DeviceCreate(BaseModel):
    """Schema cho tạo device mới (admin)"""
    device_uid: str
    name: str
    type: Optional[str] = None
    owner_uid: Optional[str] = None

class DeviceUpdate(BaseModel):
    """Schema cho cập nhật device"""
    name: Optional[str] = None
    type: Optional[str] = None
    status: Optional[str] = None

class DeviceResponse(BaseModel):
    """Schema cho response device (có thêm member_count)"""
    id: int
    device_uid: str
    name: str
    type: Optional[str] = None
    status: str
    owner_uid: str
    created_at: Optional[datetime] = None
    member_count: int = 1
    
    class Config:
        from_attributes = True