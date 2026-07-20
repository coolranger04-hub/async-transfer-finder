"""assist.org client. Pulls the Cal-GETC / IGETC approved-course list for a college.

assist.org requires an XSRF token cookie to be echoed back as a header, so we
prime a session against the homepage first.
"""
from __future__ import annotations
import httpx

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")

LIST_TYPES = {"IGETC": 3, "Cal-GETC": 8, "CSUGE": 4, "UCTCA": 1}


class AssistClient:
    def __init__(self):
        self._client = httpx.Client(timeout=60, headers={
            "User-Agent": UA, "Accept": "application/json, text/plain, */*",
            "Referer": "https://assist.org/",
        })
        self._client.get("https://assist.org/")  # prime cookies
        xsrf = self._client.cookies.get("X-XSRF-TOKEN")
        if xsrf:
            self._client.headers["X-XSRF-TOKEN"] = xsrf

    def latest_academic_year_id(self) -> int:
        r = self._client.get("https://assist.org/api/AcademicYears")
        years = r.json()
        # pick the most recent
        return max(y["id"] for y in years)

    def approved_courses(self, institution_id: int, list_type: str = "Cal-GETC",
                         academic_year_id: int | None = None) -> dict:
        """Return {COURSE_IDENTIFIER: {'areas': [...codes], 'title': str}} for current, active courses."""
        lt = LIST_TYPES[list_type]
        yr = academic_year_id or self.latest_academic_year_id()
        r = self._client.get(
            "https://assist.org/api/transferability/courses",
            params={"institutionId": institution_id, "listType": list_type,
                    "academicYearId": yr},
        )
        data = r.json()
        out: dict[str, dict] = {}
        for c in data.get("courseInformationList", []):
            ident = c.get("identifier")
            if not ident:
                continue
            # keep only currently-active area mappings (endTermCode empty = open-ended)
            areas = sorted({
                a["code"].strip() for a in c.get("transferAreas", [])
                if not a.get("endTermCode")
            })
            if not areas:
                continue
            out[ident.upper()] = {"areas": areas, "title": c.get("courseTitle", "")}
        return out
