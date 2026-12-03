# B-session findings — V923/V924/V923b + V925–V928B (PS5 14.20)

**Date:** 2026-11-07  
**Scope:** canvas UAF info-leak attempts (roundRect/moveTo writer into owned slot) and follow-up diagnostics. All probes/files created in this session use the **B** convention where applicable to avoid conflicts with the parallel session.

## 1) Summary

| Probe | Beacon | Result |
|---|---|---|
| **V923** (roundRect leak) | `V923-` | **52 loads**: stopped at `BOOT→PREFLIGHT→ARM`, never reached `CANARY`. Crash is post-reclaim `ctx.save()` canary (per index/V925). |
| **V924** (moveTo fallback, B-session file) | `V924-` | **8 loads**, same shape as V923. |
| **V923b** (Vector-order A/B copy) | `V923B-` | Same failure mode observed in logs (`BOOT→PREFLIGHT→ARM` repeats). |
| **V925** (post-free survival matrix) | `V925-` | 5 cases: `pf-lw` **CRASH** (no result) after PRE; `pf-save` **CRASH**; `pf-spray-scan` **SURVIVED** `SPRAY_SCAN hits=0`; `pf-spray-save` **CRASH** after ARM (=V923 repro); `alias8` **no result/CRASH** after PRE → `ALLDONE`. |
| **V926B** (alias check, V573 pattern) | `V926B-` | ✅ **SUCCESS**: `POST-UAF ctx=OK`, `SPRAY n=300`, `READ lw=7777.77`, **`RECLAIM CONFIRMED-marker=7777.77`**, **`WRITE ok=true` (9999.99)**, **`ALIAS idx=8`** (rerun showed `idx=4`), `DASH/FILL/TX` OK, `DONE`. Same-type alias + bidirectional R/W **confirmed on 14.20**. |
| **V927B** (lineDash round-trip, live alias) | `V927B-` | ✅ **SUCCESS**: alias `idx=18`; lineDash `empty/two/four/eight/f64` `ok=true`; odd `[5,15,25]→[5,15,25,5,15,25]` (spec duplication, not a failure); `XCHK eq=true`; `DONE`. |
| **V928B** (lineDash growth, live alias) | `V928B-` | ✅ **SUCCESS**: alias `idx=11`; sizes `0..1024` all `ok=true`; `GROW-DONE allOk=true`; `XCHK eq=true`; `DONE`. |
| **V929B** (path writers on LIVE alias, directed) | `V929B-` | ✅ **SUCCESS**: alias `idx=1`; all writers survived (`beginPath+moveTo`, `lineTo`, `rect`, `arc`, `roundRect`); `POST-LW=9999.99`; `WR-DONE note=ptr-written-but-unreadable-via-API`. Writers safe on live alias, but internally written pointer remains **unreadable** via Canvas API / without AB-owned slot. |
| **V930B** (ImageData surface, live alias) | `V930B-` | ✅ Completed; APIs behaved normally on alias (cross-check `eq=true`). `putImageData` roundtrip with `alpha=4` showed `63:63:63:4` vs `1:2:3:4`. |
| **V931B** (putImageData verify) | `V931B-` | ✅ Isolated: same `alpha=4` result on **normal and alias** (`1:2:3:255` ok, `1:2:3:4` → `63:63:63:4`). General PS5 14.20 premultiply/low-alpha behavior, **not alias-related, not a leak**. |
| **V932B** (alias surface sweep) | `V932B-` | ✅ **SUCCESS**: `TextMetrics/Gradient/Pattern/Path2D/isPointInPath` all normal on alias; cross-alias state sanity OK; `SWEEP-DONE no-ptr-leak-surface`. No anomalies. |
| **V933B** (alias render readback, H2) | `V933B-` | ✅ Completed (all `S-OK`, `idx=7`). Baseline normal==alias; composite multiply/screen differed (expected). `transform/shadow/clip/alpha` showed same `head+sum` as baseline — **false anomaly**: V933B fingerprinted only first 16 bytes (top-left background pixels unchanged in those cases). |
| **V934B** (readback verify, sampled pixels) | `V934B-` | ✅ **Resolved V933B anomaly**: normal vs alias **identical** for `base/transform/shadow/clip/alpha` (same `sum` + same sampled pixels `[0,0][3,3][6,6][12,12][1,1]`). Drawing applied correctly on alias; no readback/render anomaly, **no leak**. |
| **V935B** (capability sweep) | `V935B-` | ✅ Inventory on 14.20: **available** `createImageBitmap`(ok,close), `Worker`, `MessageChannel`, `structuredClone`, `FinalizationRegistry`, `WeakRef`, `Atomics`, `performance.now`. **Not available** `OffscreenCanvas`, `SharedArrayBuffer`/`crossOriginIsolated=false`, `WebGL/WebGL2`(null), `WebGPU`, `Wasm`, `ArrayBuffer.transfer`. |
| **V936B** (createImageBitmap/ImageBitmap surface) | `V936B-` | ✅ All normal: from canvas/ImageData, crop/resize, `(sx,sy,sw,sh)`, premultiply/colorspace, `drawImage(ImageBitmap)` readback. `SWEEP-DONE no-ptr-leak-surface`. No anomaly/leak. |
| **V937B** (Worker + transfer/clone surface) | `V937B-` | ✅ (rerun after worker-script syntax fix): `ab-transfer` OK (`len=16,view0=42,mainDetachedLen=0`), `imageBitmap-clone` OK (`8x8,hasClose`), `structuredClone-nested` OK. `SWEEP-DONE no-ptr-leak-surface`. No anomaly/leak. |
| **V938B** (APNG Bug 321753 test, candidate) | `V938B-` | ⚠️ Decode OK. Control red. Trigger frame green; most uncovered red. `(17,0)` differed between trigger/trigger2 loads → prompted V939B. Not a confirmed leak. |
| **V939B** (APNG boundary isolate) | `V939B-` | 6 iters in-session: `varyN=0`, `(17,0)=0:0:238:63` stable (off0/trigger file). Prompted shift/row dump. |
| **V940B** (APNG boundary shift) | `V940B-` | ⚠️ off0 (same file as V939B trigger) gave `(17,0)=0:0:0:0` (**different across sessions** vs V939B) — value not globally deterministic. off2 (fcTL x=2) showed frame-placement confusion (green at x0-1; anomalies at x16 `35:191:189:128`, inside-edge issues) → 321753-class dimension/bounds confusion suspected. |
| **V941B** (APNG row dump y=0/1) | `V941B-` | ⚠️ Anomalous bytes beyond frame (off0: x21/22 `aeaeaf`-patterned; off2: placement confusion + x16/x18 anomalies). JS-readable. |
| **V942B** (APNG OOB characterize, 4 iters) | `V942B-` | ✅ **Confirms OOB read of variable memory (info disclosure, 321753-class active on 14.20):** boundary pixels vary across iterations (`7f3bbd80`,`b7000020`,`0000ee3f`,`15/0e/00aeaeaf`, `aeaeaeaf` filler) while stable regions remain correct. JS-readable. Not yet a proven pointer/ASLR leak. |
| **V943B** (APNG OOB 64-bit groupings) | `V943B-` | ⚠️ Non-filler 64-bit groupings **vary across iterations/runs** (e.g. `2387d98000000000`→`7f6a550c00000000`→`000000000000ee3f`; `3f9bc58007aeaeaf`; off2 `ffffff3f/ffffff1f` forms), confirming **changing memory content** exposed. Heuristic only — not proof of pointers/ASLR defeat. |
| **V944B** (APNG OOB grooming controllability) | `V944B-` | `markerABCD=0` in all scans (3 runs). Simple AB/string grooming did **not** land markers in leaked qwords. Values still vary. |
| **V945B** (APNG OOB image-path grooming) | `V945B-` | `ABCD/AABBCCDD/11223344 = 0` across baseline + image-path groom (AB/canvas+ImageData+ImageBitmap/Blob). **No marker controllability demonstrated**. Disclosure still variable (e.g. `0029eb8014003319`, `000000001674ed39`). |
| **V946B** (APNG OOB geometry/size characterization) | `V946B-` | ✅ **Anomaly tracks frame edge (321753-class geometry confirmed):** y=0 shows in-frame green up to `frW-1`, then OOB/variable bytes starting at/after `frW` (`aeaeaeaf` filler + variable bytes) — pattern shifts with `frW` (8/16/32) and changes values with wider stride (128×64, fr16). Rows at/below `y=frH` around sampled area = default red (`ff0000ff`) clean. Primitive is edge/stride-related OOB read into output; content remains variable/uncontrolled by V944B/V945B grooming. |
| **V947B** (APNG OOB window, wide dump ×3) | `V947B-` | ✅ **Stable skeleton + variable slots (candidate disclosure characterized):** window `frW-4..frW+15`, rows `0,1,2,3,frH-1` identical within iteration. Structural pattern relative to `frW` is stable (`green|gap|aeaeaeaf run|aeaeaee5|zeros`). **Variable slots** near edge/prefix change across iterations (e.g. f64_fr16 x17 `0→0000ee3f`; f64_fr32 x33/x35 toggle `0000ee3f/0`; f128_fr16#1 x16=`2ef33916`, x18=`efe96980`). Confirms JS-readable OOB of **live/variable memory** with a repeatable window; **controllability/pointer utility still unproven** (V944B/V945B markers=0). |
| **V948B** (APNG OOB variable-slot harvest, 6 runs, cb=948a) | `V948B-` | ✅ **Live memory content leaked (variable), incl. string-like bytes (not pointer-proven):** qwords at `frW..frW+8` (y0-2) vary across runs/iters. Notable: run1 `f128_fr16#0` leaked `7068726468617269`/`6e696e2e00515154` (ASCII-like: `phrdhari`/`nin.\0QQT`) and `1f3f716161aeaeaf`; other runs show `8787002000000000`, `cf27658000000000/2ef3391600000000`, `1a9e4f1d07aeaeaf`, `af636d8000000000`, `8fdb7d8000000000`, `9f2d678007aeaeaf`, `ffffffffffffffff`/`00000000ffff` in slots, plus `0000ee3f` patterns. Filler/skeleton remains. **Confirms info disclosure of arbitrary memory content; controllability/ASLR-pointer utility still unproven.** |
| **V949B** (APNG OOB expand: offsets/stride) | `V949B-` | **No useful expansion:** `x_offset` (2,8) kept OOB edge anchored at `frW=16` (not shifted to `xo+frW`) with placement confusion; `y_offset` cases (y8) showed no sampled anomaly (rows red). Larger stride/size (`256x64`,`128x128`) preserved same edge pattern with some variable bytes further in-row (e.g. `ef576980`,`8c593f14`,`bfcb6580`,`6b6d6d64`-like) but **no enlarged/controllable window**. Focused expansion check negative for exploitability gain. |
| **V933** (A-session link `V933A`, probe `v933-vector-reclaim.html`, beacon `V933-`) | `V933-` | On 14.20 auto `cases=8`: **no HIT, no CRASH, MISS×2** (`str-mixed-diag n=3000`); `ctx300-save` survived with canary unchanged (`lw=7777.77`). **No readable-byte FastMalloc reclaim window opened** by tested cases → Canvas 768B context bytes path remains blocked for info leak. |
| **V950B** (APNG OOB churn/interleave groom, hypothesis+stop rule) | `V950B-` | Pending run. Stop rule: markers=0 + random variation => stop APNG branch. |

## 2) What this proves

- **Same-type alias is alive and stable on 14.20** (V573 pattern): UAF → spray 2D (no stale-ctx touch before spray) → confirmed alias + typed state R/W + stable `getLineDash/setLineDash` (incl. growth).
- **V923/V924 class is blocked in its current form:** V925 shows any call on the **stale wrapper** after free (`lineWidth` read / `save`) crashes, and `pf-spray-save` (AB spray + `save` canary) crashes — so “AB owns slot + call `save/roundRect/moveTo` on stale ctx + scan AB for WebKit-written pointer” **cannot complete** on 14.20 as implemented.
- **AB spray+scan alone** survived but reported `hits=0` (no visible aliasing of the freed slot by those zeroed ABs in that case).

## 3) The remaining wall

- **Info leak / ASLR (heap pointer, raw bytes)** remains unsolved in-browser for this chain. Alias gives **typed** state-field R/W, not raw object memory / pointers. Forging vector metadata without a known **mapped** address returns to the blind crash-oracle problem (per `docs/STRATEGY.md`, in-browser surface largely exhausted).

## 4) Files created/updated (B-session, separate)

- `probes/canvas-uaf/v924-moveTo-leak.html` (fallback writer; `V924-`)
- `probes/canvas-uaf/v923b-vector-order-verify.html` (A/B copy)
- `probes/canvas-uaf/v926B-alias-check.html` (`V926B-`)
- `probes/canvas-uaf/v927B-lineDash-alias-diag.html` (`V927B-`)
- `probes/canvas-uaf/v928B-lineDash-grow-diag.html` (`V928B-`)
- `probes/canvas-uaf/v929B-writer-on-live-alias.html` (`V929B-`)
- `probes/canvas-uaf/v930B-imageData-alias-surface.html` (`V930B-`)
- `probes/canvas-uaf/v931B-putImageData-verify.html` (`V931B-`)
- `probes/canvas-uaf/v932B-alias-surface-sweep.html` (`V932B-`)
- `probes/canvas-uaf/v933B-alias-render-readback.html` (`V933B-`)
- `probes/canvas-uaf/v934B-readback-verify.html` (`V934B-`)
- `probes/canvas-uaf/v935B-capability-sweep.html` (`V935B-`)
- `probes/canvas-uaf/v936B-createImageBitmap-surface.html` (`V936B-`)
- `probes/canvas-uaf/v937B-worker-transfer-surface.html` (`V937B-`)
- `probes/canvas-uaf/v938B-apng-321753-oobread.html` (`V938B-`, + `v938b_trigger.apng`/`v938b_control.apng`)
- `probes/canvas-uaf/v939B-apng-boundary-isolate.html` (`V939B-`)
- `probes/canvas-uaf/v940B-apng-boundary-shift.html` (`V940B-`, + `v940b_off0/off2.apng`)
- `probes/canvas-uaf/v941B-apng-row-dump.html` (`V941B-`)
- `probes/canvas-uaf/v942B-apng-oob-characterize.html` (`V942B-`)
- `probes/canvas-uaf/v943B-apng-oob-qwords.html` (`V943B-`)
- `probes/canvas-uaf/v944B-apng-oob-groom.html` (`V944B-`)
- `probes/canvas-uaf/v945B-apng-oob-image-groom.html` (`V945B-`)
- `probes/canvas-uaf/v946B-apng-oob-geometry.html` (`V946B-`, + `v946b_f64_fr8/16/32.apng`, `v946b_f128_fr16.apng`)
- `probes/canvas-uaf/v947B-apng-oob-window.html` (`V947B-`)
- `probes/canvas-uaf/v948B-apng-oob-harvest.html` (`V948B-`)
- `probes/canvas-uaf/v949B-apng-oob-expand.html` (`V949B-`, + `v949b_*.apng`)
- `probes/canvas-uaf/v950B-apng-oob-churn-groom.html` (`V950B-`)
- `docs/reports/v923-offset-verification.md`
- `docs/reports/v925-v928B-session-findings.md` (this file)
- `probes/index.html` updated on server/local to include B probes

**Convention:** new B-session probes use a number + `B` suffix (e.g. `V926B`) to avoid conflict with the parallel session.

## 5) Recommended next steps

1. **If pursuing an in-browser leak:** only via carefully scoped, separate B probes; avoid stale-ctx calls after AB reclaim. Any forge/read without a mapped anchor is high crash risk.
2. **Align with `STRATEGY.md`:** external signal (e.g. loader/klog on real IP) to resolve mapped layout, or investigate a different leak-class primitive.
3. **Do not re-run V923/V924 as-is** expecting `CANARY` — V925 isolates the crash cause.

*End of report.*