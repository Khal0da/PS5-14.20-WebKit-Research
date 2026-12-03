
import re, json, urllib.parse, collections

log = 'host-beacons.log'
raws = []
for line in open(log, 'r', errors='replace'):
    if 'PlayStation' not in line or 'V991' not in line:
        continue
    try:
        d = json.loads(line)
    except Exception:
        continue
    m = re.search(r'V991-RAW\?d=([^&"\s]+)', d.get('path', ''))
    if not m:
        continue
    body = urllib.parse.unquote(m.group(1))
    p = body.split('|')
    if len(p) < 4:
        continue
    cb, case, off, hx = p[0], p[1], p[2], p[3]
    try:
        ba = bytes.fromhex(hx)
    except Exception:
        continue
    raws.append((cb, case, int(off.split('=')[1]), ba))

# Collect 8-byte qwords at every alignment 0..7
qwords = collections.Counter()
alignment_counts = collections.Counter()
for cb, case, off, ba in raws:
    for a in range(8):
        i = a
        while i + 8 <= len(ba):
            v = int.from_bytes(ba[i:i+8], 'little')
            if 0x100000000 <= v < 0x800000000000:
                qwords[v] += 1
                alignment_counts[a] += 1
            i += 1

# Top qwords by frequency
print('===== TOP qwords (freq>=3) =====')
for v, n in qwords.most_common():
    if n < 3:
        break
    print('0x%x  x%d' % (v, n))

# Cluster by high 16 bits
clusters = collections.defaultdict(collections.Counter)
for v, n in qwords.items():
    clusters[(v >> 32) & 0xFFFF][v] += n
print('\n===== clusters (high16 -> count of distinct values) =====')
for hi, c in sorted(clusters.items(), key=lambda x: -sum(x[1].values())):
    if sum(c.values()) < 5:
        continue
    print('high16=0x%04x  distinct=%d  total_hits=%d  sample=%s' % (
        hi, len(c), sum(c.values()), ' '.join('0x%x' % v for v in list(c)[:4])))

# Alignment distribution
print('\n===== qword alignment distribution (hits) =====')
for a in range(8):
    print('align %d: %d' % (a, alignment_counts[a]))

# 16-byte aligned pointers only (heap objects)
print('\n===== 16-aligned qwords in 0x8000000000..0x9000000000 =====')
seen16 = set()
for cb, case, off, ba in raws:
    for a in range(8):
        i = a
        while i + 8 <= len(ba):
            v = int.from_bytes(ba[i:i+8], 'little')
            if v >= 0x8000000000 and v < 0x9000000000 and (v % 16 == 0) and v not in seen16:
                seen16.add(v)
                # find neighbors
                print('0x%x  (from %s %s off=%d @%d)' % (v, cb, case, off, i))
            i += 1
print('total unique 16-aligned: %d' % len(seen16))
