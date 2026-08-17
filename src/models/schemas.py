
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class PricingModel(str, Enum):
    FREE = "FREE"
    FREEMIUM = "FREEMIUM"
    PAID = "PAID"
    ENTERPRISE = "ENTERPRISE"


class Source(BaseModel):
    name: str
    url: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- Startup --
class StartupData(BaseModel):
    employeeCount: Optional[int] = None


class StartupContent(BaseModel):
    entityName: str
    data: StartupData = Field(default_factory=StartupData)


class StartupRecord(BaseModel):
    schemaVersion: str = "1.0"
    recordType: str = "STARTUP"
    source: Source
    content: StartupContent
    collectedAt: datetime = Field(default_factory=_now)

    @field_validator("recordType")
    @classmethod
    def _lock_type(cls, v):
        if v != "STARTUP":
            raise ValueError("recordType must be STARTUP")
        return v


# ---------------------------------------------------------------- Product --
class ProductContent(BaseModel):
    productName: str  # added -- see module docstring, point 2
    startupName: str
    pricingModel: PricingModel


class ProductRecord(BaseModel):
    schemaVersion: str = "1.0"
    recordType: str = "PRODUCT"
    source: Source
    content: ProductContent
    collectedAt: datetime = Field(default_factory=_now)

    @field_validator("recordType")
    @classmethod
    def _lock_type(cls, v):
        if v != "PRODUCT":
            raise ValueError("recordType must be PRODUCT")
        return v


# ---------------------------------------------------------- Research Paper --
class ResearchPaperContent(BaseModel):
    title: str
    authors: List[str]
    paper_url: str
    github_url: Optional[str] = None
    github_stars: Optional[int] = None
    published_date: datetime


class ResearchPaperRecord(BaseModel):
    schemaVersion: str = "1.0"
    recordType: str = "RESEARCH_PAPER"
    content: ResearchPaperContent
    collectedAt: datetime = Field(default_factory=_now)

    @field_validator("recordType")
    @classmethod
    def _lock_type(cls, v):
        if v != "RESEARCH_PAPER":
            raise ValueError("recordType must be RESEARCH_PAPER")
        return v


# ------------------------------------------------------------------- Job --
class JobContent(BaseModel):
    company: str
    date: datetime
    is_remote: bool
    role_family: str


class JobRecord(BaseModel):
    schemaVersion: str = "1.0"
    recordType: str = "JOB"
    source: Source  # added -- see module docstring, point 3
    content: JobContent
    collectedAt: datetime = Field(default_factory=_now)


# ------------------------------------------------------------------ News --
class NewsContent(BaseModel):
    title: str
    summary: str
    published_date: datetime


class NewsRecord(BaseModel):
    schemaVersion: str = "1.0"
    recordType: str = "NEWS"  # schema designed from scratch -- see docstring, point 4
    source: Source
    content: NewsContent
    collectedAt: datetime = Field(default_factory=_now)
