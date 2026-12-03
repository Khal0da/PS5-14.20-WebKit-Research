
import re, json, urllib.parse, collections

log = 'host-beacons.log'
# ---- Parse PTR beacons (all iterations) ----
ptr_entries = []  # (cb, case, it, [(align, off, value)])
for line in open(log, 'r', errors='replace'):
    if 'PlayStation' not in line or 'V991' not in line:
        continue
    try:
        d = json.loads(line)
    except Exception:
        continue
    m = re.search(r'V991-PTR\?d=([^&"\s]+)', d.get('path', ''))
    if not m:
        continue
    body = urllib.parse.unquote(m.group(1))
    p = body.split('|')
    if len(p) < 3:
        continue
    cb, case_it, rest = p[0], p[1], p[2]
    # case_it = "wide256#3"
    if '#' not in case_it:
        continue
    case, it = case_it.split('#')
    it = int(it)
    # parse pointer list: "a0@0:3ff0000000;a0@8:10000000000;..."
    for seg in rest.split(';'):
        if '@' not in seg or ':' not in seg:
            continue
        loc, valhex = seg.split(':')
        align = int(loc[1])  # a0 -> 0
        off = int(loc.split('@')[1])
        try:
            v = int(valhex, 16)
        except Exception:
            continue
        ptr_entries.append((cb, case, it, align, off, v))

# ---- Also parse RAW beacons (it=0 only, full dump) ----
raw_entries = []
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
    case_name, it = case.split('#')
    it = int(it)
    raw_entries.append((cb, case_name, it, int(off.split('=')[1]), ba))

total_iters = len(set((cb, it) for cb, case, it, align, off, v in ptr_entries))
print('===== TOTAL iterations (from PTR): %d =====' % total_iters)
print('iterations per load:')
load_iters = collections.Counter()
for cb, case, it, align, off, v in ptr_entries:
    load_iters[cb] += 1
for cb, n in sorted(load_iters.items()):
    print('  %s: %d ptr-hits' % (cb, n))

# ---- Filter: 8-aligned, in libWebKit range, appear in >= 50% iterations ----
# Track per-value: set of (cb, it)
ptr_iters = collections.defaultdict(set)
for cb, case, it, align, off, v in ptr_entries:
    if v % 8 != 0:
        continue
    if not (0x800000000 <= v < 0x900000000):
        continue
    ptr_iters[v].add((cb, it))

print('\n===== FILTERED pointers (8-aligned, in range, >= 50%% iters) =====')
filtered = {v: its for v, its in ptr_iters.items() if len(its) >= total_iters * 0.5}
for v in sorted(filtered):
    print('0x%08x  %d/%d iters (%.0f%%)' % (v, len(filtered[v]), total_iters, 100.0*len(filtered[v])/total_iters))

# ---- Histogram high-16 for filtered ----
print('\n===== HISTOGRAM high-16 (filtered) =====')
bins = collections.Counter()
for v, its in filtered.items():
    bins[(v >> 16) & 0xFFFF] += len(its)
for hi, n in bins.most_common():
    print('0x%04x  hits=%d' % (hi, n))

# ---- Cluster stats ----
print('\n===== CLUSTER STATS (filtered) =====')
clusters = collections.defaultdict(list)
for v, its in filtered.items():
    clusters[(v >> 16) & 0xFFFF].append((v, its))
for hi, vals in sorted(clusters.items()):
    vs = [v for v, _ in vals]
    mn, mx = min(vs), max(vs)
    span = mx - mn
    n_iters = sum(len(its) for _, its in vals)
    print('0x%04x  distinct=%d  span=0x%x (%d KB)  it_hits=%d  sample=%s' % (
        hi, len(vals), span, span//1024, n_iters,
        ' '.join('0x%x' % v for v in sorted(vs)[:4])))

# ---- Cluster differences ----
print('\n===== CLUSTER PAIR DIFFERENCES =====')
cluster_mins = {}
cluster_maxs = {}
for hi, vals in clusters.items():
    vs = [v for v, _ in vals]
    cluster_mins[hi] = min(vs)
    cluster_maxs[hi] = max(vs)
# print pairs
his = sorted(cluster_mins.keys())
for i in range(len(his)):
    for j in range(i+1, len(his)):
        hi, hj = his[i], his[j]
        diff_min = cluster_mins[hj] - cluster_mins[hi]
        diff_max = cluster_maxs[hj] - cluster_maxs[hi]
        print('0x%04x vs 0x%04x: min-min=0x%x  max-max=0x%x  span_diff=0x%x' % (
            hi, hj, diff_min, diff_max, diff_max - diff_min))

# ---- Self-references: pointer in leak region ----
print('\n===== SELF-REFERENCES (ptr in leak region ±1MB) =====')
# Get leak ranges from RAW
leak_ranges = {}  # (cb, it) -> (start_va_approx, end_va_approx) — we don't have VA, only file offsets
# Instead: check if pointer value appears as a file offset in any RAW dump (i.e., pointer points to itself region)
# Simpler: check if any pointer's low 12 bits == any RAW offset
raw_offsets = set()
for cb, case, it, off, ba in raw_entries:
    for i in range(0, len(ba), 1):
        raw_offsets.add(off + i)
self_refs = 0
for v, its in filtered.items():
    for (cb, it) in its:
        # check if v mod 4096 matches any raw offset mod 4096
        pass
# Just report: how many filtered pointers are page-aligned
page_aligned = [v for v in filtered if v % 0x1000 == 0]
print('page-aligned (0x1000) among filtered: %d' % len(page_aligned))
for v in page_aligned:
    print('  0x%x  %d/%d' % (v, len(filtered[v]), total_iters))

# ---- Outliers: clusters with < 3 distinct values or single hit ----
print('\n===== SINGLE-HIT / LOW-CONFIDENCE pointers =====')
low = {v: its for v, its in ptr_iters.items() if len(its) < total_iters * 0.5 and len(its) >= 1}
# group by high-16
low_bins = collections.Counter()
for v in low:
    low_bins[(v >> 16) & 0xFFFF] += 1
for hi, n in low_bins.most_common():
    if n >= 2:
        print('0x%04x  low-confidence values=%d' % (hi, n))

# ---- Top 20 by iteration coverage ----
print('\n===== TOP 20 by iteration coverage =====')
sorted_ptrs = sorted(filtered.items(), key=lambda x: -len(x[1]))
for v, its in sorted_ptrs[:20]:
    print('0x%08x  %d/%d iters' % (v, len(its), total_iters))

# ---- Offset stability: which offsets are stable across iters ----
print('\n===== OFFSET STABILITY (per case, across iters) =====')
# For each case, collect PTR offsets that appear in all iters
case_offset_iters = collections.defaultdict(lambda: collections.defaultdict(set))
for cb, case, it, align, off, v in ptr_entries:
    if v % 8 != 0 or not (0x800000000 <= v < 0x900000000):
        continue
    case_offset_iters[case][(align, off)].add((cb, it))
for case in sorted(case_offset_iters):
    stable = [(k, len(v)) for k, v in case_offset_iters[case].items() if len(v) >= total_iters * 0.5]
    if stable:
        print('%s: %d stable offsets' % (case, len(stable)))
        for (align, off), n in stable[:8]:
            print('  a%d@%d  %d/%d' % (align, off, n, total_iters))
