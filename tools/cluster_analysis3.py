
import re, json, urllib.parse, collections

log = 'host-beacons.log'
ptr_entries = []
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
    if '#' not in case_it:
        continue
    case, it = case_it.split('#')
    it = int(it)
    for seg in rest.split(';'):
        if '@' not in seg or ':' not in seg:
            continue
        loc, valhex = seg.split(':')
        align = int(loc[1])
        off = int(loc.split('@')[1])
        try:
            v = int(valhex, 16)
        except Exception:
            continue
        ptr_entries.append((cb, case, it, align, off, v))

total_iters = len(set((cb, it) for cb, case, it, align, off, v in ptr_entries))
print('TOTAL iterations:', total_iters)

# ---- Lower threshold: >= 25% of iterations ----
ptr_iters = collections.defaultdict(set)
for cb, case, it, align, off, v in ptr_entries:
    if v % 8 != 0:
        continue
    if not (0x800000000 <= v < 0x900000000):
        continue
    ptr_iters[v].add((cb, it))

print('\n===== pointers appearing in >= 25%% of iterations =====')
filtered25 = {v: its for v, its in ptr_iters.items() if len(its) >= total_iters * 0.25}
print('count:', len(filtered25))
for v in sorted(filtered25, key=lambda x: -len(filtered25[x])):
    print('0x%08x  %d/%d (%.0f%%)' % (v, len(filtered25[v]), total_iters, 100.0*len(filtered25[v])/total_iters))

# ---- Histogram high-16 for >= 25% ----
print('\n===== HISTOGRAM high-16 (>=25%%) =====')
bins = collections.Counter()
for v, its in filtered25.items():
    bins[(v >> 16) & 0xFFFF] += len(its)
for hi, n in bins.most_common():
    print('0x%04x  hits=%d' % (hi, n))

# ---- Cluster stats for >= 25% ----
print('\n===== CLUSTER STATS (>=25%%) =====')
clusters = collections.defaultdict(list)
for v, its in filtered25.items():
    clusters[(v >> 16) & 0xFFFF].append((v, its))
for hi, vals in sorted(clusters.items()):
    vs = [v for v, _ in vals]
    mn, mx = min(vs), max(vs)
    span = mx - mn
    n_iters = sum(len(its) for _, its in vals)
    print('0x%04x  distinct=%d  span=0x%x (%d KB)  it_hits=%d' % (
        hi, len(vals), span, span//1024, n_iters))

# ---- Cluster pair differences ----
print('\n===== CLUSTER PAIR DIFFS (>=25%%) =====')
cluster_mins = {}
cluster_maxs = {}
for hi, vals in clusters.items():
    vs = [v for v, _ in vals]
    cluster_mins[hi] = min(vs)
    cluster_maxs[hi] = max(vs)
his = sorted(cluster_mins.keys())
for i in range(len(his)):
    for j in range(i+1, len(his)):
        hi, hj = his[i], his[j]
        print('0x%04x vs 0x%04x: min-min=0x%x  max-max=0x%x' % (
            hi, hj, cluster_mins[hj]-cluster_mins[hi], cluster_maxs[hj]-cluster_maxs[hi]))

# ---- Pointers appearing in ALL 4 loads (100% navigation coverage) ----
print('\n===== pointers in ALL 4 loads (navigation coverage) =====')
nav_coverage = collections.defaultdict(set)
for cb, case, it, align, off, v in ptr_entries:
    if v % 8 != 0 or not (0x800000000 <= v < 0x900000000):
        continue
    nav_coverage[v].add(cb)
all_loads = {v for v, cbs in nav_coverage.items() if len(cbs) == 4}
print('count:', len(all_loads))
for v in sorted(all_loads)[:30]:
    print('0x%08x  loads=%s' % (v, ','.join(sorted(nav_coverage[v]))))

# ---- Offset stability: which (align,off) appear in all iters for a given case ----
print('\n===== STABLE OFFSETS (appear in >= 50%% iters, per case) =====')
case_off_iters = collections.defaultdict(lambda: collections.defaultdict(set))
for cb, case, it, align, off, v in ptr_entries:
    if v % 8 != 0 or not (0x800000000 <= v < 0x900000000):
        continue
    case_off_iters[case][(align, off)].add((cb, it))
for case in sorted(case_off_iters):
    stable = [(k, len(v)) for k, v in case_off_iters[case].items() if len(v) >= total_iters * 0.5]
    if stable:
        print('%s: %d stable offsets' % (case, len(stable)))
        # show distinct values at stable offsets
        vals_at = collections.defaultdict(set)
        for cb, c, it, align, off, v in ptr_entries:
            if c != case: continue
            if (align, off) not in [k for k, _ in stable]: continue
            vals_at[(align, off)].add(v)
        for (align, off), n in stable[:10]:
            vs = vals_at[(align, off)]
            print('  a%d@%d  %d/%d iters  vals=%s' % (align, off, n, total_iters, ','.join('0x%x'%v for v in sorted(vs)[:4])))

# ---- Unique pointer count per iteration (not hit count) ----
print('\n===== UNIQUE pointers per iteration =====')
per_iter = collections.defaultdict(set)
for cb, case, it, align, off, v in ptr_entries:
    if v % 8 != 0 or not (0x800000000 <= v < 0x900000000):
        continue
    per_iter[(cb, case, it)].add(v)
for key in sorted(per_iter)[:6]:
    print('%s: %d unique ptrs' % (key, len(per_iter[key])))
