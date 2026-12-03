
import re, json, urllib.parse, collections

log = 'host-beacons.log'
raws = []   # (cb, case, off, bytes, iter)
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

# ---- 1) Extract 8-aligned pointers in libWebKit range ----
# track per (value) -> set of (cb, case, off, iter_index)
ptr_iters = collections.defaultdict(set)
ptr_offsets = collections.defaultdict(list)
for cb, case, off, ba in raws:
    # reconstruct iter from case#N
    it = int(case.split('#')[1])
    for a in range(8):
        i = a
        while i + 8 <= len(ba):
            v = int.from_bytes(ba[i:i+8], 'little')
            if 0x800000000 <= v < 0x900000000 and (v % 8 == 0):
                ptr_iters[v].add((cb, it))
                ptr_offsets[v].append(off + i)
            i += 1

# ---- 2) Histogram high-16 bits ----
print('===== HISTOGRAM high-16 bits =====')
bins = collections.Counter()
for v in ptr_iters:
    bins[(v >> 16) & 0xFFFF] += len(ptr_iters[v])
for hi, n in bins.most_common():
    print('0x%04x  hits=%d' % (hi, n))

# ---- 3) Cluster stats: min/max/span ----
print('\n===== CLUSTER STATS (high-16) =====')
clusters = collections.defaultdict(list)
for v, itset in ptr_iters.items():
    clusters[(v >> 16) & 0xFFFF].append((v, itset))
for hi, vals in sorted(clusters.items()):
    vs = [v for v, _ in vals]
    mn, mx = min(vs), max(vs)
    span = mx - mn
    n_iters = sum(len(itset) for _, itset in vals)
    # outlier: distinct from main cluster?
    print('0x%04x  distinct=%d  span=0x%x (%d KB)  it_hits=%d  sample=%s' % (
        hi, len(vals), span, span//1024, n_iters,
        ' '.join('0x%x' % v for v in sorted(vs)[:4])))

# ---- 4) Outlier validation: appear in >= 50% iterations? ----
total_iters = len(set((cb, it) for cb, case, off, ba in raws for it in [int(case.split('#')[1])]))
print('\n===== TOTAL iterations: %d =====' % total_iters)
print('\n===== OUTLIERS (high-16 not in main clusters 0x83c/0x881) =====')
main = {0x83c9, 0x83ca, 0x83cb, 0x8810, 0x8811}
for hi, vals in sorted(clusters.items()):
    if hi in main:
        continue
    for v, itset in vals:
        pct = 100.0 * len(itset) / total_iters
        if pct >= 50:
            print('0x%08x  it_hits=%d/%d (%.0f%%)  SPAN=?' % (v, len(itset), total_iters, pct))
        else:
            pass  # fragment, skip

# ---- 5) Self-references: pointer inside leak region ± 1MB ----
print('\n===== SELF-REFERENCES (ptr within leak±1MB) =====')
leak_ranges = []
for cb, case, off, ba in raws:
    leak_ranges.append((off, off + len(ba)))
found_self = 0
for v, itset in ptr_iters.items():
    for (cb, it) in itset:
        # find corresponding raw
        for cb2, case2, off2, ba2 in raws:
            if cb2 != cb:
                continue
            if int(case2.split('#')[1]) != it:
                continue
            # check if v in [off2-1MB, off2+len+1MB] as a file offset? No — v is VA, not file offset.
            # Instead: check if v matches any other pointer's offset pattern (i.e., pointer points to itself region)
            pass
# Instead: check if pointer value modulo 0x1000 == 0 (page aligned) — code pointer hint
print('page-aligned (0x1000) pointers:')
page_aligned = [v for v in ptr_iters if v % 0x1000 == 0]
for v in sorted(page_aligned)[:20]:
    print('  0x%x  hits=%d' % (v, len(ptr_iters[v])))
print('total page-aligned: %d' % len(page_aligned))

# ---- 6) Fixed difference between clusters ----
print('\n===== CLUSTER DIFFERENCES (0x881 - 0x83c) =====')
c83 = [v for v in ptr_iters if (v >> 16) & 0xFFFF in (0x83c9, 0x83ca, 0x83cb)]
c88 = [v for v in ptr_iters if (v >> 16) & 0xFFFF in (0x8810, 0x8811)]
if c83 and c88:
    mn83, mx83 = min(c83), max(c83)
    mn88, mx88 = min(c88), max(c88)
    print('0x83c: min=0x%x max=0x%x span=0x%x' % (mn83, mx83, mx83-mn83))
    print('0x881: min=0x%x max=0x%x span=0x%x' % (mn88, mx88, mx88-mn88))
    print('min-min diff: 0x%x' % (mn88 - mn83))
    print('max-max diff: 0x%x' % (mx88 - mx83))

# ---- 7) Top 20 pointers by iteration coverage ----
print('\n===== TOP 20 by iteration coverage =====')
sorted_ptrs = sorted(ptr_iters.items(), key=lambda x: -len(x[1]))
for v, itset in sorted_ptrs[:20]:
    print('0x%08x  %d/%d iters  offsets=%s' % (v, len(itset), total_iters, ','.join(str(o) for o in ptr_offsets[v][:4])))
