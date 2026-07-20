"""RSCCD adapter: Santa Ana College + Santiago Canyon College.

Backed by their Ellucian Colleague Self-Service instance. Reverse-engineered
JSON endpoints:
  GET  /Student/Courses/Search           -> HTML carrying the anti-forgery token
  POST /Student/Courses/PostSearchCriteria (SectionListing view) -> sections
"""
from __future__ import annotations
import json
import re
import time
from typing import Optional

import httpx

from .base import CollegeAdapter, CollegeMeta, Section

BASE = "https://colss-prod.cloud.rsccd.edu"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")

META = CollegeMeta(
    key="rsccd",
    name="Rancho Santiago CCD",
    campuses=["Santa Ana College", "Santiago Canyon College"],
    assist_ids={"Santa Ana College": 14, "Santiago Canyon College": 66},
    rmp_school_ids={
        "Santiago Canyon College": "U2Nob29sLTQyNjM=",
        # Santa Ana resolved lazily in the RMP module if needed
    },
)


def _looks_async_online(methods: list[str], meetings: list[dict], comments: str) -> bool:
    if not any("online" in m.lower() for m in methods):
        return False
    for mt in meetings or []:
        if (mt.get("DaysOfWeekDisplay") or "").strip():
            return False
        if (mt.get("StartTimeDisplay") or "").strip():
            return False
    c = (comments or "").lower()
    if "live session" in c or "scheduled zoom" in c or ("must attend" in c and "zoom" in c):
        return False
    return True


class RSCCDAdapter(CollegeAdapter):
    meta = META

    def __init__(self, client: Optional[httpx.Client] = None):
        self._client = client or httpx.Client(
            timeout=90, verify=True, headers={"User-Agent": UA}, follow_redirects=True
        )
        self._token: Optional[str] = None

    def _ensure_token(self):
        if self._token:
            return
        r = self._client.get(f"{BASE}/Student/Courses/Search")
        m = re.search(r'__RequestVerificationToken[^>]*value="([^"]+)"', r.text)
        if not m:
            raise RuntimeError("Could not obtain RSCCD anti-forgery token")
        self._token = m.group(1)

    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json, charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
            "__RequestVerificationToken": self._token or "",
        }

    def list_terms(self) -> list[dict]:
        self._ensure_token()
        payload = _search_payload(page=1)
        r = self._client.post(f"{BASE}/Student/Courses/PostSearchCriteria",
                              content=json.dumps(payload), headers=self._headers())
        data = r.json()
        out = []
        for t in data.get("TermFilters", []):
            code = t.get("Value") if isinstance(t, dict) else None
            label = t.get("Description") if isinstance(t, dict) else None
            if code:
                out.append({"code": code, "label": label or code})
        return out

    def search_sections(self, term, subjects=None, keyword=None, async_online_only=True):
        self._ensure_token()
        results: list[Section] = []
        page = 1
        while page <= 6:
            payload = _search_payload(page=page, term=term, subjects=subjects, keyword=keyword)
            r = self._client.post(f"{BASE}/Student/Courses/PostSearchCriteria",
                                  content=json.dumps(payload), headers=self._headers())
            try:
                data = r.json()
            except Exception:
                break
            for s in data.get("Sections", []):
                methods = s.get("InstructionalMethodsDisplay") or []
                meetings = s.get("FormattedMeetingTimes") or []
                comments = s.get("Comments") or ""
                is_ao = _looks_async_online(methods, meetings, comments)
                if async_online_only and not is_ao:
                    continue
                fac = (s.get("FacultyDisplay") or ["Staff"])[0]
                results.append(Section(
                    section=s.get("SectionNameDisplay", ""),
                    title=s.get("SectionTitleDisplay") or s.get("FullTitleDisplay") or "",
                    term=s.get("TermDisplay", ""),
                    dates=s.get("DatesDisplay", ""),
                    credits=(s.get("CreditsDisplay") or "").replace(".00000", ""),
                    faculty=fac,
                    availability=s.get("AvailabilityStatusDisplay", ""),
                    instructional_methods=methods,
                    comments=comments,
                    is_async_online=is_ao,
                ))
            if page >= data.get("TotalPages", 1):
                break
            page += 1
            time.sleep(0.15)
        return results


def _search_payload(page=1, term=None, subjects=None, keyword=None):
    return {
        "keyword": keyword, "terms": [term] if term else [], "requirement": None,
        "subjects": subjects or [], "courseTypes": [], "topicCodes": [], "days": [],
        "locations": [], "faculty": [], "onlineCategories": None, "keywordComponents": [],
        "startTime": None, "endTime": None, "startsAtTime": None, "endsAtTime": None,
        "pageNumber": page, "sortOn": "None", "sortDirection": "Ascending",
        "quantityPerPage": 30, "searchResultsView": "SectionListing",
    }
