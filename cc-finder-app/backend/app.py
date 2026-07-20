"""CC Course Finder API.

Endpoints:
  GET  /api/colleges                       -> available colleges
  GET  /api/colleges/{key}/terms           -> terms for a college
  POST /api/search                         -> async-online sections + RMP
  POST /api/audit                          -> Cal-GETC/IGETC gap analysis
  POST /api/audit-and-find                 -> audit, then sections for each gap
"""
from __future__ import annotations
import time
from typing import Optional

from cachetools import TTLCache
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from colleges import get_adapter, list_colleges
from assist_client import AssistClient
from articulation import ArticulationClient
import rmp
import ge_audit

app = FastAPI(title="CC Course Finder", version="0.2.0")

# Lock this down to your deployed frontend origin in production.
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

# --- simple caches so we don't hammer the upstreams ---
_sections_cache = TTLCache(maxsize=256, ttl=1800)     # 30 min
_assist_cache = TTLCache(maxsize=64, ttl=86400)        # 24 h
_artic_cache = TTLCache(maxsize=256, ttl=86400)        # 24 h


# ---------- models ----------
class SearchReq(BaseModel):
    college: str = "rsccd"
    term: str
    subjects: Optional[list[str]] = None
    keyword: Optional[str] = None
    ge_area: Optional[str] = None       # e.g. "4" or "3B"; filters to approved courses
    list_type: str = "Cal-GETC"
    include_rmp: bool = True


class APExam(BaseModel):
    exam: str
    score: int


class CourseTaken(BaseModel):
    college: Optional[str] = None
    code: str


class AuditReq(BaseModel):
    college: str = "rsccd"
    campus: Optional[str] = None        # which campus' assist list to use
    list_type: str = "Cal-GETC"
    ap: list[APExam] = []
    courses: list[CourseTaken] = []


class AuditFindReq(AuditReq):
    term: str
    include_rmp: bool = True


# ---------- helpers ----------
def _assist_courses(college_key: str, campus: Optional[str], list_type: str) -> dict:
    adapter = get_adapter(college_key)
    campus = campus or adapter.meta.campuses[-1]
    inst_id = adapter.meta.assist_ids[campus]
    ckey = (inst_id, list_type)
    if ckey in _assist_cache:
        return _assist_cache[ckey]
    data = AssistClient().approved_courses(inst_id, list_type)
    _assist_cache[ckey] = data
    return data


def _assist_courses_all_campuses(college_key: str, list_type: str) -> dict:
    """Union of approved courses across every campus of a district. A course counts
    for an area if it's approved for that area at ANY campus in the district."""
    adapter = get_adapter(college_key)
    merged: dict = {}
    for campus in adapter.meta.campuses:
        for ident, info in _assist_courses(college_key, campus, list_type).items():
            if ident not in merged:
                merged[ident] = {"areas": set(info["areas"]), "title": info["title"]}
            else:
                merged[ident]["areas"].update(info["areas"])
    return {k: {"areas": sorted(v["areas"]), "title": v["title"]} for k, v in merged.items()}


def _enrich_and_serialize(sections, meta, include_rmp):
    school_ids = rmp.resolve_school_ids(meta) if include_rmp else ()
    seen: dict[str, dict | None] = {}
    out = []
    for s in sections:
        r = None
        if include_rmp:
            if s.faculty not in seen:
                seen[s.faculty] = rmp.lookup(s.faculty, school_ids)
                time.sleep(0.2)
            r = seen[s.faculty]
        out.append({
            "section": s.section, "title": s.title, "term": s.term, "dates": s.dates,
            "credits": s.credits, "faculty": s.faculty, "availability": s.availability,
            "comments": s.comments, "rmp": r,
            "campus": s.campus,
            "seats_available": s.seats_available,
            "seats_capacity": s.seats_capacity,
            "seats_waitlisted": s.seats_waitlisted,
        })
    return out


# ---------- routes ----------
@app.get("/api/colleges")
def colleges():
    return list_colleges()


@app.get("/api/colleges/{key}/terms")
def terms(key: str):
    try:
        return get_adapter(key).list_terms()
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.post("/api/search")
def search(req: SearchReq):
    try:
        adapter = get_adapter(req.college)
    except KeyError as e:
        raise HTTPException(404, str(e))

    subjects = req.subjects
    approved = None
    if req.ge_area:
        approved = _assist_courses_all_campuses(req.college, req.list_type)
        # narrow subjects to those that have an approved course in the area (speeds search)
        wanted = {ident for ident, v in approved.items()
                  if any(a == req.ge_area or a.startswith(req.ge_area) for a in v["areas"])}
        subjects = sorted({ident.split()[0] for ident in wanted}) or subjects

    ckey = (req.college, req.term, tuple(subjects or []), req.keyword)
    if ckey in _sections_cache:
        sections = _sections_cache[ckey]
    else:
        sections = adapter.search_sections(req.term, subjects=subjects, keyword=req.keyword)
        _sections_cache[ckey] = sections

    # if filtering by GE area, keep only sections whose course is approved for it
    if approved and req.ge_area:
        def ok(sec):
            base = " ".join(sec.section.split("-")[:2])  # e.g. "PSYC C1000"
            info = approved.get(base.upper())
            return info and any(a == req.ge_area or a.startswith(req.ge_area) for a in info["areas"])
        sections = [s for s in sections if ok(s)]

    return {"count": len(sections),
            "sections": _enrich_and_serialize(sections, adapter.meta, req.include_rmp)}


@app.post("/api/audit")
def audit(req: AuditReq):
    approved = _assist_courses(req.college, req.campus, req.list_type)
    profile = {"ap": [a.model_dump() for a in req.ap],
               "courses": [c.model_dump() for c in req.courses]}
    done, remaining, notes = ge_audit.audit(profile, approved)
    return {
        "fulfilled": [{"area": a, "desc": d, "via": v} for a, d, v in done],
        "remaining": [{"area": a, "desc": d, "need": n} for a, d, n, _ in remaining],
        "notes": notes,
    }


@app.post("/api/audit-and-find")
def audit_and_find(req: AuditFindReq):
    a = audit(AuditReq(**req.model_dump(exclude={"term", "include_rmp"})))
    gaps = []
    for gap in a["remaining"]:
        res = search(SearchReq(college=req.college, term=req.term, ge_area=gap["area"],
                               list_type=req.list_type, include_rmp=req.include_rmp))
        gaps.append({"area": gap["area"], "desc": gap["desc"],
                     "sections": res["sections"]})
    return {"audit": a, "gaps": gaps}


@app.get("/healthz")
def healthz():
    return {"ok": True, "service": "CC Course Finder"}


# ---------- major tracker (articulation agreements) ----------
_SENDING_IDS = {"rsccd": {"Santa Ana College": 14, "Santiago Canyon College": 66}}


class MajorFindReq(BaseModel):
    college: str = "rsccd"
    campus: str = "Santiago Canyon College"
    receiving_id: int
    agreement_key: str
    term: str
    ap: list[APExam] = []
    courses: list[CourseTaken] = []
    include_rmp: bool = True


def _artic():
    return ArticulationClient()


@app.get("/api/universities")
def universities(campus: str = "Santiago Canyon College"):
    sid = _SENDING_IDS["rsccd"].get(campus)
    if not sid:
        raise HTTPException(400, f"Unknown campus {campus}")
    ckey = ("univ", sid)
    if ckey in _artic_cache:
        return _artic_cache[ckey]
    data = _artic().receiving_institutions(sid)
    _artic_cache[ckey] = data
    return data


@app.get("/api/majors")
def majors(receiving_id: int, campus: str = "Santiago Canyon College"):
    sid = _SENDING_IDS["rsccd"].get(campus)
    if not sid:
        raise HTTPException(400, f"Unknown campus {campus}")
    ckey = ("majors", sid, receiving_id)
    if ckey in _artic_cache:
        return _artic_cache[ckey]
    data = _artic().majors(sid, receiving_id)
    _artic_cache[ckey] = data
    return data


@app.post("/api/major-plan")
def major_plan(req: MajorFindReq):
    ckey = ("agr", req.agreement_key)
    if ckey in _artic_cache:
        agreement = _artic_cache[ckey]
    else:
        agreement = _artic().requirements(req.agreement_key)
        _artic_cache[ckey] = agreement

    # what the student already has (normalize to bare course codes at any campus)
    have = {c.code.strip().upper() for c in req.courses}
    # AP credit toward major prep is university-specific; we don't auto-apply it,
    # but we surface it so the student can check each course's AP substitution.
    ap_list = [f"{a.exam} ({a.score})" for a in req.ap if a.score >= 3]

    adapter = get_adapter(req.college)
    rows = []
    for r in agreement["requirements"]:
        satisfied_by = None
        for opt in r["options"]:
            if all(cc.upper() in have for cc in opt["courses"]):
                satisfied_by = " + ".join(opt["courses"])
                break
        # find async sections for the CC courses that satisfy this requirement
        sections = []
        if not satisfied_by and not r["no_articulation"]:
            wanted = {cc.upper() for opt in r["options"] for cc in opt["courses"]}
            subjects = sorted({w.split()[0] for w in wanted})
            ckey2 = (req.college, req.term, tuple(subjects), None)
            if ckey2 in _sections_cache:
                secs = _sections_cache[ckey2]
            else:
                secs = adapter.search_sections(req.term, subjects=subjects)
                _sections_cache[ckey2] = secs
            for s in secs:
                base = " ".join(s.section.split("-")[:2]).upper()
                if base in wanted:
                    sections.append(s)
            sections = _enrich_and_serialize(sections, adapter.meta, req.include_rmp)
        rows.append({
            "receiving": r["receiving"],
            "receiving_title": r["receiving_title"],
            "options": r["options"],
            "no_articulation": r["no_articulation"],
            "satisfied_by": satisfied_by,
            "sections": sections,
        })

    done = sum(1 for x in rows if x["satisfied_by"])
    return {
        "agreement": {"name": agreement["name"], "receiving": agreement["receiving"],
                      "sending": agreement["sending"], "year": agreement["year"]},
        "total": len(rows), "satisfied": done,
        "ap_note": ap_list,
        "requirements": rows,
    }


# --- serve the frontend from this same service (one deploy, one URL) ---
# Mounted LAST so it never shadows the /api routes above.
import os
from fastapi.staticfiles import StaticFiles

_FRONTEND = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.isdir(_FRONTEND):
    app.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")
