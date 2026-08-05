#!/usr/bin/env python3
"""Verify the bundled ICD-10-CM codes against the NLM Clinical Tables API.
Build-time verification only (not a runtime dependency)."""
import json
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

TS = pathlib.Path(__file__).resolve().parents[1] / "web/src/lib/icd10-codes.ts"
API = "https://clinicaltables.nlm.nih.gov/api/icd10cm/v3/search"

# Parse { code: 'X', description: 'Y'|"Y", category: ... }
entry_re = re.compile(r"\{\s*code:\s*'([^']+)',\s*description:\s*(['\"])(.*?)\2\s*,")
text = pathlib.Path(TS).read_text()
entries = [(m.group(1), m.group(3)) for m in entry_re.finditer(text)]
print(f"parsed {len(entries)} entries from icd10-codes.ts\n")


def lookup(code):
    q = urllib.parse.urlencode({"sf": "code", "df": "code,name", "terms": code, "maxList": "20"})
    with urllib.request.urlopen(f"{API}?{q}", timeout=15) as r:
        data = json.load(r)
    pairs = data[3] or []
    for c, name in pairs:
        if c == code:
            return name
    return None  # exact code not present


missing, diffs, ok = [], [], 0
for code, mine in entries:
    try:
        official = lookup(code)
    except Exception as e:  # noqa
        print(f"ERROR  {code}: {type(e).__name__}", file=sys.stderr)
        official = "<error>"
    if official is None:
        missing.append(code)
    elif official.strip().lower() != mine.strip().lower():
        diffs.append((code, mine, official))
    else:
        ok += 1
    time.sleep(0.05)

print(f"=== EXACT-MATCH: {ok}/{len(entries)} ===\n")
print(f"=== MISSING (code not valid per NLM): {len(missing)} ===")
for c in missing:
    print(f"  {c}")
print(f"\n=== DESCRIPTION DIFFERS ({len(diffs)}) — (ours) vs [official] ===")
for c, mine, off in diffs:
    print(f"  {c}\n     ours: {mine}\n     NLM : {off}")
