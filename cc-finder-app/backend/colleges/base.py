"""Base interface every college/district adapter implements.

Adding a new college later (e.g. Ohlone) = create a new subclass that fills these
methods. Nothing else in the app needs to change.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Section:
    section: str
    title: str
    term: str
    dates: str
    credits: str
    faculty: str
    availability: str
    instructional_methods: list[str]
    comments: str
    is_async_online: bool
    campus: str = ""             # "SAC" or "SCC"
    seats_available: Optional[int] = None
    seats_capacity: Optional[int] = None
    seats_waitlisted: Optional[int] = None
    rmp: Optional[dict] = None  # filled in by the RMP enricher


@dataclass
class CollegeMeta:
    key: str                 # "rsccd"
    name: str                # "Rancho Santiago CCD"
    campuses: list[str]      # ["Santa Ana College", "Santiago Canyon College"]
    assist_ids: dict         # {"Santa Ana College": 14, "Santiago Canyon College": 66}
    rmp_school_ids: dict     # {"Santa Ana College": "...", "Santiago Canyon College": "..."}
    terms: list[dict] = field(default_factory=list)  # [{"code":"2026FA","label":"Fall 2026"}]


class CollegeAdapter(ABC):
    meta: CollegeMeta

    @abstractmethod
    def list_terms(self) -> list[dict]:
        """Return available terms as [{'code':..., 'label':...}]."""

    @abstractmethod
    def search_sections(
        self,
        term: str,
        subjects: Optional[list[str]] = None,
        keyword: Optional[str] = None,
        async_online_only: bool = True,
    ) -> list[Section]:
        """Return sections matching the filters."""
