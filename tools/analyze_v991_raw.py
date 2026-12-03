
import re, json, urllib.parse, collections, sys

log = 'host-beacons.log'
raws = []   # (cb, case, off, bytes)
sums = []
verdicts = []
dones = []
for line in open(log, 'r', errors='replace'):
    if 'PlayStation' not in line or 'V991' not in line:
        continue
    try:
        d = json.loads(line)
    except Exception:
        continue
    m = re.search(r'V991-([A-Z\-]+)\?d=([^&"\s]+)', d.get('path', ''))
    if not m:
        continue
    tag, body = m.group(1), urllib.parse.unquote(m.group(2))
    if tag in ('VERDICT', 'DONE', 'SUM'):
        (verdicts if tag == 'VERDICT' else dones if tag == 'DONE' else sums).append(body)
    elif tag == 'RAW':
        p = body.split('|')
        if len(p) >= 4:
            cb, case, offs, hexs = p[0], p[1], p[2], p[3]
            try:
                ba = bytes.fromhex(hexs)
            except Exception:
                continue
            raws.append((cb, case, int(offs.split('=')[1]), ba))

print('===== VERDICT =====')
for v in verdicts: print(v)
print('\n===== DONE =====')
for v in dones: print(v)
print('\n===== SUM (unique) =====')
seen = set()
for s in sums:
    if s in seen: continue
    seen.add(s); print(s)

print('\n===== RAW inventory =====')
inv = collections.Counter()
for cb, case, off, ba in raws:
    inv[(cb, case, off, len(ba))] += 1
for k, n in sorted(inv.items()):
    print(k, 'x', n)

# ---- pointer scanning on the leaked byte stream ----
def canon(v):
    return v < 0x800000000000

def scan(ba):
    hits = []
    for a in range(8):
        i = a
        while i + 8 <= len(ba):
            v = int.from_bytes(ba[i:i+8], 'little')
            if 0x100000000 <= v < 0x800000000000 and (v & 7) == 0:
                hits.append((i, v))
            i += 1
    # group runs of >=3 hits spaced exactly 8 apart
    runs = []
    cur = [hits[0]] if hits else []
    for prev, h in zip(hits, hits[1:]):
        if h[0] - prev[0] == 8:
            cur.append(h)
        else:
            if len(cur) >= 3: runs.append(cur)
            cur = [h]
    if len(cur) >= 3: runs.append(cur)
    return hits, runs

print('\n===== pointer-like qwords (16B+ aligned, >=4GB) and object runs =====')
for cb, case, off, ba in raws:
    hits, runs = scan(ba)
    if not hits: continue
    print('--- %s %s off=%d len=%d  hits=%d runs=%d' % (cb, case, off, len(ba), len(hits), len(runs)))
    for run in runs[:3]:
        vals = ['%x' % v for _, v in run]
        print('    run@%d: %s' % (run[0][0], ' '.join(vals[:8])))
    if not runs:
        for i, v in hits[:6]:
            print('    @%d %x' % (i, v))

print('\n===== ascii strings (len>=5) in leaked streams =====')
for cb, case, off, ba in raws:
    s = ''.join(chr(c) if 32 <= c < 127 else '.' for c in ba)
    found = re.findall(r'[ -~]{5,}', s)
    found = [f for f in found if f.strip('. ') and not set(f) <= set('af')]
    if found:
        print('--- %s %s off=%d' % (cb, case, off))
        for f in found[:12]:
            print('    %r' % f)

print('\n===== cross-load byte equality (same case+off, different cb) =====')
bykey = collections.defaultdict(dict)
for cb, case, off, ba in raws:
    bykey[(case, off)][cb] = ba
for key, d in sorted(bykey.items()):
    if len(d) < 2: continue
    cbs = sorted(d)
    base = d[cbs[0]]
    eq = []
    for cb in cbs[1:]:
        other = d[cb]
        n = min(len(base), len(other))
        same = sum(1 for i in range(n) if base[i] == other[i])
        eq.append('%s:%.0f%%' % (cb, 100.0*same/n))
    print(key, 'vs', ' '.join(eq))
