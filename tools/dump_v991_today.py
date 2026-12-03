
import re, urllib.parse, collections, json, sys

path = 'host-beacons.log'
rows = []
for line in open(path, 'r', errors='replace'):
    if 'PlayStation' not in line:
        continue
    if 'V991' not in line:
        continue
    try:
        d = json.loads(line)
    except Exception:
        continue
    m = re.search(r'V991-([A-Z\-]+)\?d=([^&"\s]+)', d.get('path', ''))
    if not m:
        continue
    tag = m.group(1)
    body = urllib.parse.unquote(m.group(2))
    rows.append((d.get('t'), tag, body))

cbs = collections.Counter()
for t, tag, body in rows:
    cbs[body.split('|')[0]] += 1
print('cb counts:', dict(cbs))

def show(tags, limit=None):
    n = 0
    seen = set()
    for t, tag, body in rows:
        if tag not in tags:
            continue
        if body in seen:
            continue
        seen.add(body)
        print(f'[{t}] {tag}: {body}')
        n += 1
        if limit and n >= limit:
            break

print()
print('===== VERDICT =====')
show({'VERDICT'})
print()
print('===== DONE =====')
show({'DONE'})
print()
print('===== SUM (all unique) =====')
show({'SUM'})
print()
print('===== PTR (case summary) =====')
show({'PTR'})
print()
print('===== RAW windows =====')
show({'RAW'})
