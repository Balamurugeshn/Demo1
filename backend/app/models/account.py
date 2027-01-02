from uuid import UUID, uuid4
from sqlmodel import SQLModel, Field
from sqlalchemy import Column, JSON

class Account(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    email: str = Field(unique=True, index=True, max_length=320)
    name: str = Field(max_length=120)
    password_hash: str | None = None
    google_sub: str | None = Field(default=None, unique=True)
    role: str = Field(default="user")
    preferences: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
