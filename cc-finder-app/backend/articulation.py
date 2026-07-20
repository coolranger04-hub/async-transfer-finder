"""assist.org articulation-agreement client.

Turns a sending college + receiving university + major into a structured list of
requirements: each requirement is a receiving course (or a group like "complete 2
of the following"), plus the community-college courses that satisfy it and the
OR/AND logic between them.
"""
from __future__ import annotations
import json
import httpx

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")


class ArticulationClient:
    def __init__(self):
        self._client = httpx.Client(timeout=60, headers={
            "User-Agent": UA, "Accept": "application/json, text/plain, */*",
            "Referer": "https://assist.org/",
        })
        self._client.get("https://assist.org/")
        xsrf = self._client.cookies.get("X-XSRF-TOKEN")
        if xsrf:
            self._client.headers["X-XSRF-TOKEN"] = xsrf

    def latest_year(self) -> int:
        r = self._client.get("https://assist.org/api/AcademicYears")
        return max(y["id"] for y in r.json())

    def latest_year_for(self, sending_id: int, receiving_id: int) -> int:
        """The most recent academic year that actually has a published agreement for
        this sending->receiving pair (the global newest catalog year is often empty)."""
        agr = self._client.get(f"https://assist.org/api/institutions/{sending_id}/agreements").json()
        years = set()
        for a in agr:
            if a["institutionParentId"] == receiving_id:
                years.update(a.get("receivingYearIds", []))
        return max(years) if years else self.latest_year()

    def receiving_institutions(self, sending_id: int) -> list[dict]:
        """UC/CSU campuses this college has agreements with."""
        agr = self._client.get(f"https://assist.org/api/institutions/{sending_id}/agreements").json()
        recv_ids = {a["institutionParentId"] for a in agr}
        allinst = self._client.get("https://assist.org/api/institutions").json()
        out = []
        for i in allinst:
            if i["id"] not in recv_ids:
                continue
            name = i["names"][-1]["name"]
            cat = _system_of(name)
            if cat:  # only UC/CSU
                out.append({"id": i["id"], "name": name, "system": cat})
        out.sort(key=lambda x: (x["system"], x["name"]))
        return out

    def majors(self, sending_id: int, receiving_id: int, year_id: int | None = None) -> list[dict]:
        year_id = year_id or self.latest_year_for(sending_id, receiving_id)
        r = self._client.get("https://assist.org/api/agreements", params={
            "receivingInstitutionId": receiving_id, "sendingInstitutionId": sending_id,
            "academicYearId": year_id, "categoryCode": "major",
        })
        reports = r.json().get("reports", [])
        return [{"label": x["label"], "key": x["key"]} for x in reports]

    def requirements(self, key: str) -> dict:
        """Parse one agreement into requirement rows."""
        r = self._client.get("https://assist.org/api/articulation/Agreements",
                              params={"Key": key})
        res = r.json()["result"]
        arts = json.loads(res["articulations"]) if isinstance(res.get("articulations"), str) else res.get("articulations", [])

        def _field(v):
            return json.loads(v) if isinstance(v, str) else (v or {})
        recv_i = _field(res.get("receivingInstitution"))
        send_i = _field(res.get("sendingInstitution"))
        year_i = _field(res.get("academicYear"))
        def _name(inst):
            names = inst.get("names") if isinstance(inst, dict) else None
            if names:
                return names[-1].get("name", "")
            return inst.get("code", "").strip() if isinstance(inst, dict) else ""

        reqs = []
        for a in arts:
            art = a.get("articulation") or {}
            if art.get("type") != "Course":
                continue
            rc = art.get("course") or {}
            recv = f"{rc.get('prefix','')} {rc.get('courseNumber','')}".strip()
            recv_title = rc.get("courseTitle", "")
            sa = art.get("sendingArticulation") or {}
            options = _parse_sending(sa)
            reqs.append({
                "receiving": recv,
                "receiving_title": recv_title,
                "options": options,                 # list of {"courses":[...], "note":...}
                "no_articulation": not options,      # university course with no CC equivalent
                "subjects": sorted({c.split()[0] for opt in options for c in opt["courses"]}),
            })
        return {
            "name": res.get("name", ""),
            "receiving": _name(recv_i),
            "sending": _name(send_i),
            "year": year_i.get("code", "") if isinstance(year_i, dict) else "",
            "requirements": reqs,
        }


def _system_of(name: str) -> str | None:
    if "University of California" in name:
        return "UC"
    csu_markers = ("California State", "San Diego State", "San Jose State",
                   "San Francisco State", "Cal Poly", "California Polytechnic",
                   "Humboldt", "Sonoma State", "California Maritime")
    if any(m in name for m in csu_markers):
        return "CSU"
    return None


def _parse_sending(sa: dict) -> list[dict]:
    """Return a list of satisfying options. Each option is a set of CC courses that
    together satisfy the requirement (AND); the list itself is the OR set."""
    reason = sa.get("noArticulationReason")
    if reason:
        return []
    options = []
    for grp in sa.get("items", []) or []:
        courses = []
        for c in grp.get("items", []) or []:
            if c.get("type") == "Course":
                code = f"{c.get('prefix','')} {c.get('courseNumber','')}".strip()
                if code:
                    courses.append(code)
        if courses:
            options.append({"courses": courses,
                            "conjunction": grp.get("courseConjunction", "And")})
    return options
