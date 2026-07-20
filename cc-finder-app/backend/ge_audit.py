#!/usr/bin/env python3
"""GE audit: AP exams + completed CC courses -> fulfilled vs remaining Cal-GETC/IGETC areas."""
import json, sys

# ---- Cal-GETC pattern (students starting F2025+) ----
CALGETC = {
    "1A": ("English Composition", 1), "1B": ("Critical Thinking & Composition", 1),
    "1C": ("Oral Communication", 1),
    "2":  ("Mathematical Concepts & Quantitative Reasoning", 1),
    "3A": ("Arts", 1), "3B": ("Humanities", 1),
    "4":  ("Social & Behavioral Sciences (2 courses, 2+ disciplines)", 2),
    "5A": ("Physical Science", 1), "5B": ("Biological Science", 1), "5C": ("Science Laboratory", 1),
    "6":  ("Ethnic Studies", 1),
}
# IGETC (pre-F2025 catalog rights) differs: 4 needs 3 courses(9 units), adds 6A LOTE (UC), 7 Ethnic Studies, 1C CSU-only.

# ---- Cal-GETC Standards AP chart (score >= 3). value: list of area options; "+5C" = also satisfies lab ----
AP_CHART = {
    "art history": ["3A", "3B"], "biology": ["5B+5C"], "calculus ab": ["2"], "calculus bc": ["2"],
    "chemistry": ["5A+5C"], "chinese language and culture": ["3B"], "comparative government and politics": ["4"],
    "computer science principles": [], "computer science a": [],  # no Cal-GETC area
    "english language and composition": ["1A"], "english literature and composition": ["1A"],
    "environmental science": ["5A+5C"], "european history": ["3B", "4"],
    "french language and culture": ["3B"], "german language and culture": ["3B"],
    "human geography": ["4"], "italian language and culture": ["3B"],
    "japanese language and culture": ["3B"], "latin": ["3B"],
    "macroeconomics": ["4"], "microeconomics": ["4"], "music theory": ["3A"],
    "physics 1": ["5A+5C"], "physics 2": ["5A+5C"], "physics c electricity and magnetism": ["5A+5C"],
    "physics c mechanics": ["5A+5C"], "precalculus": [],  # not in chart
    "psychology": ["4"], "spanish language and culture": ["3B"], "spanish literature and culture": ["3B"],
    "statistics": ["2"], "us government and politics": ["4"], "us history": ["3B", "4"],
    "world history": ["3B", "4"], "seminar": [], "research": [],
}

def norm(s): return s.lower().replace(".", "").replace(":", "").replace("&", "and").replace("ap ", "").strip()

def audit(profile, cc_course_areas):
    """cc_course_areas: {course_identifier: {"areas": ["4I"...->mapped to top areas], "title": str}}"""
    pattern = dict(CALGETC)
    slots = {a: {"need": n, "filled": []} for a, (_, n) in pattern.items()}
    notes = []

    def area_top(code):
        # collapse sub-codes like 4I -> 4 for Cal-GETC counting; keep 1A/1B/1C/3A/3B/5A/5B/5C as-is
        return code if code in slots else (code[0] if code[0] in slots else None)

    # candidates: (label, [area options], also_5C)
    cands = []
    for ap in profile.get("ap", []):
        name, score = norm(ap["exam"]), ap.get("score", 0)
        if score < 3:
            notes.append(f"AP {ap['exam']} (score {score}): below 3, no Cal-GETC credit."); continue
        opts = AP_CHART.get(name)
        if opts is None:
            notes.append(f"AP {ap['exam']}: not recognized — check spelling."); continue
        if not opts:
            notes.append(f"AP {ap['exam']}: gives units but fills no Cal-GETC area."); continue
        clean, lab = [], False
        for o in opts:
            if o.endswith("+5C"): clean.append(o[:-3]); lab = True
            else: clean.append(o)
        cands.append((f"AP {ap['exam']} ({score})", clean, lab))
    for c in profile.get("courses", []):
        info = cc_course_areas.get(c["code"].upper())
        if not info:
            notes.append(f"{c['code']}: not found on the college's Cal-GETC list — no GE area (may still count as electives/major prep)."); continue
        opts = sorted({area_top(a) for a in info["areas"] if area_top(a)})
        if not opts:
            notes.append(f"{c['code']}: on list but areas outside pattern."); continue
        cands.append((f"{c['code']} — {info['title']}", opts, "5C" in info["areas"] and len(opts) > 1))

    # greedy assignment: fewest-options first, prefer areas with unmet need
    for label, opts, lab in sorted(cands, key=lambda x: len(x[1])):
        placed = False
        for o in sorted(opts, key=lambda a: -(slots[a]["need"] - len(slots[a]["filled"]))):
            if len(slots[o]["filled"]) < slots[o]["need"]:
                slots[o]["filled"].append(label); placed = True; break
        if not placed:
            slots[opts[0]]["filled"].append(label + " [extra]")
        if lab and len(slots["5C"]["filled"]) < 1:
            slots["5C"]["filled"].append(label + " [lab credit]")

    done, remaining = [], []
    for a, (desc, n) in pattern.items():
        f = slots[a]["filled"]
        if len([x for x in f if "[extra]" not in x]) >= n: done.append((a, desc, f))
        else: remaining.append((a, desc, n - len(f), f))
    return done, remaining, notes

if __name__ == "__main__":
    profile = json.load(open(sys.argv[1]))
    course_areas = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else {}
    done, rem, notes = audit(profile, course_areas)
    print("== FULFILLED ==")
    for a, d, f in done: print(f"  {a:3s} {d}\n      via: " + "; ".join(f))
    print("== REMAINING ==")
    for a, d, n, f in rem: print(f"  {a:3s} {d}  -> need {n} more course(s)")
    if notes:
        print("== NOTES ==")
        for n in notes: print("  -", n)
