"""RateMyProfessors lookup via their GraphQL endpoint.

NOTE: RMP has no official public API; this uses their site's GraphQL endpoint,
which is against their Terms of Service. Included for the personal/educational
scope discussed. Review the ToS before operating this publicly at scale.
"""
from __future__ import annotations
import functools
import httpx

GQL = "https://www.ratemyprofessors.com/graphql"
AUTH = "Basic dGVzdDp0ZXN0"  # the site's public web token
HEADERS = {"Content-Type": "application/json", "Authorization": AUTH,
           "User-Agent": "Mozilla/5.0"}

_client = httpx.Client(timeout=40, headers=HEADERS)


@functools.lru_cache(maxsize=512)
def _school_id(name: str) -> str | None:
    q = ('query { newSearch { schools(query: {text: "%s"}) '
         '{ edges { node { id name state } } } } }' % name)
    try:
        edges = _client.post(GQL, json={"query": q}).json()["data"]["newSearch"]["schools"]["edges"]
        for e in edges:
            if e["node"]["name"] == name and e["node"]["state"] == "CA":
                return e["node"]["id"]
        return edges[0]["node"]["id"] if edges else None
    except Exception:
        return None


@functools.lru_cache(maxsize=4096)
def lookup(faculty_display: str, school_ids: tuple[str, ...]) -> dict | None:
    """faculty_display like 'Cannon, Cari B.' -> rating dict or None."""
    if not faculty_display or faculty_display.lower().startswith(("staff", "tba")):
        return None
    parts = [p.strip() for p in faculty_display.split(",")]
    text = f"{parts[1].split()[0]} {parts[0]}" if len(parts) == 2 else faculty_display
    for sid in school_ids:
        q = ('query { newSearch { teachers(query: {text: "%s", schoolID: "%s"}) '
             '{ edges { node { firstName lastName avgRating avgDifficulty numRatings '
             'wouldTakeAgainPercent legacyId } } } } }' % (text, sid))
        try:
            edges = _client.post(GQL, json={"query": q}).json()["data"]["newSearch"]["teachers"]["edges"]
            if edges:
                n = edges[0]["node"]
                return {
                    "rating": n["avgRating"], "difficulty": n["avgDifficulty"],
                    "num_ratings": n["numRatings"],
                    "would_take_again": n["wouldTakeAgainPercent"],
                    "legacy_id": n["legacyId"],
                }
        except Exception:
            continue
    return None


def resolve_school_ids(meta) -> tuple[str, ...]:
    ids = list(meta.rmp_school_ids.values())
    for campus in meta.campuses:
        if campus not in meta.rmp_school_ids:
            sid = _school_id(campus)
            if sid:
                ids.append(sid)
    return tuple(ids)
