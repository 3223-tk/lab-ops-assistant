from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

DeviceStatus = Literal["in_use", "idle", "maintenance", "scrapped"]
OrderStatus = Literal["open", "processing", "closed"]


class DeviceCreate(BaseModel):
    device_code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    location: str | None = Field(default=None, max_length=64)
    status: DeviceStatus = "in_use"
    installed_at: date | None = None


class DeviceOut(DeviceCreate):
    device_id: int
    created_at: datetime


class OrderCreate(BaseModel):
    device_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=128)
    fault_desc: str | None = None
    priority: int = Field(default=2, ge=1, le=5)
    reporter: str | None = Field(default=None, max_length=32)


class OrderOut(BaseModel):
    order_id: int
    device_id: int
    title: str
    fault_desc: str | None
    priority: int
    status: OrderStatus
    reporter: str | None
    created_at: datetime
    closed_at: datetime | None


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=200)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class LoginResponse(BaseModel):
    token: str
    username: str
    role: str


class AgentRequest(BaseModel):
    question: str = Field(min_length=1, max_length=200)
    session_id: str | None = Field(default=None, max_length=64)
