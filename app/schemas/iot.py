from pydantic import BaseModel, Field, validator
from datetime import datetime

class EspHealthPayload(BaseModel):
    device_code: str
    @validator("device_code")
    def clean_device_code(cls, v):
        return v.strip()
    
    seq: int | None = None

    heart_rate: int | None = None
    spo2: int | None = None

    temperature: float | None = None 

    gas_level: float | None = 0
    humidity: float | None = None
    blood_pressure: str | None = None

    measured_at: datetime | None = None
    is_offline: bool = False

    sent_at: datetime | None = None

    class Config:
        populate_by_name = True