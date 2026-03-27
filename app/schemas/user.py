# app/schemas/user.py
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class User(BaseModel):
    """Schema cho User"""
    uid: str
    email: str
    username: Optional[str] = None
    is_admin: bool = False
    created_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

class UserCreate(BaseModel):
    """Schema cho tạo user mới"""
    email: str
    password: str
    username: Optional[str] = None
    is_admin: bool = False

class UserUpdate(BaseModel):
    """Schema cho cập nhật user"""
    username: Optional[str] = None
    is_admin: Optional[bool] = None