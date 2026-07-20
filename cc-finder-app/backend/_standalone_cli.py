#!/usr/bin/env python3
"""CC Course Finder: RSCCD (SAC/SCC) async-online section search + RateMyProfessors ratings."""
import json, re, subprocess, sys, time

RSCCD = "https://colss-prod.cloud.rsccd.edu"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
RMP_SCHOOL_IDS = {"SCC": "U2Nob29sLTQyNjM=", "SAC": "U2Nob29sLTE0NTQ="}  # SAC id resolved at runtime if needed

def curl(url, data=None, headers=None, cookies=None, save_cookies=None, timeout=90):
    cmd = ["curl", "-sk", url, "--max-time", str(timeout), "-H", f"User-Agent: {UA}"]
    for h in (headers or []): cmd += ["-H", h]
    if cookies: cmd += ["-b", cookies]
    if save_cookies: cmd += ["-c", save_cookies]
    if data is not None: cmd += ["-X", "POST", "--data", data]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout

class RSCCDClient:
    def __init__(self):
        self.cookies = "/tmp/rsccd_cookies.txt"
        page = curl(f"{RSCCD}/Student/Courses/Search", save_cookies=self.cookies)
        m = re.search(r'__RequestVerificationToken[^>]*value="([^"]+)"', page)
        self.token = m.group(1)
        self.headers = [
            "Content-Type: application/json, charset=UTF-8",
            "X-Requested-With: XMLHttpRequest",
            f"__RequestVerificationToken: {self.token}",
        ]

    def search_sections(self, keyword=None, subjects=None, terms=None, pages=3):
        """Search in SectionListing view; returns list of section dicts."""
        out, page = [], 1
        while page <= pages:
            payload = {
                "keyword": keyword, "terms": terms or [], "requirement": None,
                "subjects": subjects or [], "courseTypes": [], "topicCodes": [],
                "days": [], "locations": [], "faculty": [], "onlineCategories": None,
                "keywordComponents": [], "startTime": None, "endTime": None,
                "startsAtTime": None, "endsAtTime": None, "pageNumber": page,
                "sortOn": "None", "sortDirection": "Ascending",
                "quantityPerPage": 30, "searchResultsView": "SectionListing",
            }
            raw = curl(f"{RSCCD}/Student/Courses/PostSearchCriteria",
                       data=json.dumps(payload), headers=self.headers, cookies=self.cookies)
            try: d = json.loads(raw)
            except Exception: break
            secs = d.get("Sections") or []
            out += secs
            if page >= d.get("TotalPages", 1): break
            page += 1
        return out

def is_async_online(sec):
    """Online instructional method AND no scheduled meeting days/times."""
    methods = sec.get("InstructionalMethodsDisplay") or []
    if not any("online" in m.lower() for m in methods): return False
    if any("lec" in m.lower() and "online" not in m.lower() for m in methods): pass
    for mt in sec.get("FormattedMeetingTimes") or []:
        if (mt.get("DaysOfWeekDisplay") or "").strip(): return False
        if (mt.get("StartTimeDisplay") or "").strip(): return False
    # comments often flag required live sessions
    c = (sec.get("Comments") or "").lower()
    if "scheduled zoom" in c or "live session" in c or "must attend" in c and "zoom" in c:
        return False
    return True

def rmp_lookup(name, school_id):
    """name: 'Last, First M.' -> RMP teacher node or None"""
    if not name or name.lower().startswith(("staff", "tba")): return None
    parts = [p.strip() for p in name.split(",")]
    q = f"{parts[1].split()[0]} {parts[0]}" if len(parts) == 2 else name
    body = json.dumps({"query": 'query { newSearch { teachers(query: {text: "%s", schoolID: "%s"}) { edges { node { firstName lastName avgRating avgDifficulty numRatings wouldTakeAgainPercent legacyId } } } } }' % (q, school_id)})
    raw = curl("https://www.ratemyprofessors.com/graphql", data=body,
               headers=["Content-Type: application/json", "Authorization: Basic dGVzdDp0ZXN0"])
    try:
        edges = json.loads(raw)["data"]["newSearch"]["teachers"]["edges"]
        return edges[0]["node"] if edges else None
    except Exception:
        return None

if __name__ == "__main__":
    kw = sys.argv[1] if len(sys.argv) > 1 else "PSYC-C1000"
    term = sys.argv[2] if len(sys.argv) > 2 else "2026FA"
    c = RSCCDClient()
    secs = c.search_sections(keyword=kw, terms=[term], pages=4)
    results = []
    seen_prof = {}
    for s in secs:
        if not is_async_online(s): continue
        fac = (s.get("FacultyDisplay") or ["Staff"])[0]
        loc = "SCC" if "SCC" in json.dumps(s.get("MeetingsDisplay") or []) or "scc" in (s.get("Comments") or "").lower() else "SAC/SCC"
        if fac not in seen_prof:
            node = rmp_lookup(fac, RMP_SCHOOL_IDS["SCC"])
            if not node:
                # try SAC school
                raw = curl("https://www.ratemyprofessors.com/graphql",
                    data=json.dumps({"query": 'query { newSearch { schools(query: {text: "Santa Ana College"}) { edges { node { id name state } } } } }'}),
                    headers=["Content-Type: application/json", "Authorization: Basic dGVzdDp0ZXN0"])
                try:
                    sac_id = [e["node"]["id"] for e in json.loads(raw)["data"]["newSearch"]["schools"]["edges"] if e["node"]["name"] == "Santa Ana College" and e["node"]["state"] == "CA"][0]
                    node = rmp_lookup(fac, sac_id)
                except Exception: node = None
            seen_prof[fac] = node
            time.sleep(0.3)
        results.append({
            "section": s.get("SectionNameDisplay"),
            "title": s.get("SectionTitleDisplay") or s.get("FullTitleDisplay"),
            "term": s.get("TermDisplay"),
            "dates": s.get("DatesDisplay"),
            "credits": s.get("CreditsDisplay"),
            "faculty": fac,
            "availability": s.get("AvailabilityStatusDisplay"),
            "rmp": seen_prof[fac],
            "comments": (s.get("Comments") or "")[:200],
        })
    print(json.dumps(results, indent=1))
