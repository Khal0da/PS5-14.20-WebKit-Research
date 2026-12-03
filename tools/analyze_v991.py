#!/usr/bin/env python3
"""Analyze V991 (APNG 321753 official PoC gate) beacons from host-beacons.log.
Usage: python3 tools/analyze_v991.py [logfile] [--run cb]
"""
import json, sys, urllib.parse, collections, os

log = "host-beacons.log"
runfilter = None
args = sys.argv[1:]
i = 0
while i < len(args):
    if args[i] == "--run":
        runfilter = args[i+1]; i += 2
    else:
        log = args[i]; i += 1

rows = []
with open(log, "rb") as f:
    for line in f:
        line = line.strip()
        if not line.startswith(b"{"):
            continue
        try:
            j = json.loads(line)
        except Exception:
            continue
        p = j.get("path", "")
        if "/beacon/V991-" not in p:
            continue
        ev = j.get("event", "")
        tag = ev.split("?")[0]
        q = urllib.parse.parse_qs(ev.split("?", 1)[1]) if "?" in ev else {}
        d = (q.get("d") or [""])[0]
        parts = d.split("|")
        run = parts[0] if parts else ""
        if runfilter and run != runfilter:
            continue
        rows.append({
            "ts": j.get("ts"), "seq": j.get("seq"), "tag": tag, "run": run,
            "ua": j.get("ua", "")[:60], "parts": parts,
        })

if not rows:
    print("no V991 beacons found")
    sys.exit(0)

runs = collections.OrderedDict()
for r in rows:
    runs.setdefault(r["run"], []).append(r)

print("=== V991 runs: %d ===" % len(runs))
for run, rs in runs.items():
    ua = rs[0]["ua"]
    ps5 = "PlayStation" in ua
    print("\n---- run %s  (%s)  beacons=%d  host=%s ----" % (run, rs[0]["ts"], len(rs), "PS5" if ps5 else "other"))
    by = collections.OrderedDict()
    for r in rs:
        by.setdefault(r["tag"], []).append(r)
    for tag, trs in by.items():
        if tag in ("IT", "SUM", "VERDICT", "DONE", "IT-ERR", "FATAL", "BOOT"):
            for r in trs:
                print("  [%s] %s" % (tag, "|".join(r["parts"][1:])))
        elif tag == "ROW":
            for r in trs:
                print("  [ROW] %s" % "|".join(r["parts"][1:])[:400])
        elif tag == "DEV":
            print("  [DEV] %s" % ("|".join(trs[0]["parts"][1:])[:400]))
        elif tag == "PTR":
            for r in trs:
                print("  [PTR] %s" % ("|".join(r["parts"][1:])[:400]))
        elif tag == "RAW":
            pass
    raws = by.get("RAW", [])
    if raws:
        print("  [RAW] %d windows" % len(raws))
        for r in raws[:6]:
            print("     %s" % ("|".join(r["parts"][1:])[:300]))

# cross-run comparison for the key cases
print("\n=== cross-load summary ===")
key = ["official64", "official_offset", "ctrl_plain64", "ctrl_apng_full"]
for run, rs in runs.items():
    vals = {}
    for r in rs:
        if r["tag"] == "SUM" and len(r["parts"]) >= 2:
            name = r["parts"][1]
            body = "|".join(r["parts"][2:])
            vals[name] = body
    line = "  %-10s" % run
    for k in key:
        if k in vals:
            f = {}
            for tok in vals[k].split("|"):
                if "=" in tok:
                    a, b = tok.split("=", 1); f[a] = b
            line += "  %s[p0=%s hit=%s unif=%s op0=%s]" % (k.split("_")[0][:8], f.get("p0"), f.get("hit"), f.get("uniform"), f.get("opaque0"))
    print(line)
verdicts = []
for r in rows:
    if r["tag"] == "VERDICT":
        verdicts.append((r["run"], "|".join(r["parts"][1:])))
print("\n=== verdicts ===")
for run, v in verdicts:
    print("  %-10s %s" % (run, v))
