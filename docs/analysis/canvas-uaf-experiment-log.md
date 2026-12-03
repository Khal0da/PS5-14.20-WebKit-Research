# CVE-2026-43720 — Canvas `getContext()` UAF: experiment log (PS5 14.20)

Running record. Every entry is backed by a server-side beacon (`host-beacons.log`)
and by the probe file named in the entry. Newest entries go at the bottom.

Environment: PS5 14.20, WPE WebKit ≈ 2.40 (Safari 17.0 class), LLInt only,
libpas enabled, Gigacage disabled, no WebGL, no OffscreenCanvas.

Trigger used everywhere:

```js
var opts = {};
Object.defineProperty(opts, 'alpha', { get: function () {
  inner = canvas.getContext('2d');   // created inside dictionary conversion
  return true;
}});
canvas.getContext('bitmaprenderer', opts);  // replaces m_context -> inner freed
```

---

## Beacon / logging conventions

* Every probe posts `OBOOT`, `OTRIG`, and then a **sync** beacon (`&s=1`) after
  every single step (`R_<name>`, `MSPRAY`, `MCTX`, `MHIT`, `OSTEP`).
* Sync beacons survive a renderer crash; async ones do not. Therefore the last
  sync beacon received pinpoints the exact step that killed the renderer.
* `OBLOCK` arriving ~1.5–3.2 s after the last beacon is the reloaded page
  reporting that this op's `once` key was already used — normal.
* `once` keys are namespaced per probe+op (`v692c_<op>`), never shared, so one
  crashed op cannot block the next one.
* Server log: `/home/ps5/PS5-14.10-Jailbreak-Research/host-beacons.log`
  (also `https://ps5.mutaqan.com/host-beacons.log`).

---

## V687 — size-class oracle (2026-11-04 ~18:53)

`probes/canvas-uaf/v687.html`

| spray | result |
|---|---|
| `sz=0` (none) | `hit=7, lw=207` |
| `sz=896` | `hit=4` |
| `sz=1024`, `sz=832` | `hit=10` |
| `sz=768` | `OSPRAY made=16` then crash |

Ambiguous: the probe mixed a "find alias among fresh contexts" step with the
spray, so `hit` values cannot be attributed to the spray alone.

## V688 — idle / gc / path / attrs / save (18:57)

`probes/canvas-uaf/v688.html`

* `idle`, `gc` (8000 junk objects, no forced GC) → survive.
* `path`, `attrs`, `save` → crash.

## V689 — full crash ladder, 16×AB(768) (19:28, seq 1920–1955)

`probes/canvas-uaf/v689.html`

37 rungs, one op each, all reached `OTRIG` + `OSPRAY made=16`:

| op | outcome |
|---|---|
| `js` | survives — `OSTEP tag=[object CanvasRenderingContext2D]`, `OLATE alive` |
| `lw0` (lineWidth = 0) | crash, no `OSTEP` |
| `restore` | crash |
| `save` | crash |
| `bg` (background fill) | crash |
| `attr` (getContextAttributes) | crash |
| `canvas` (ctx.canvas) | crash |
| `scan` | crash |

Interpretation at the time: trigger never fails; the first Canvas2D memory
touch on the dead slot kills the renderer.

## V690 — live control vs no-spray calls (19:44, seq 2081–2102)

`probes/canvas-uaf/v690.html`

* `live` (24 fresh 2d contexts → alias at index 8) →
  `OSTEP hit=8, lw=0x4045000000000000` (42.0), `OLATE alive`.
  **Same-type reclaim works and every call then works.**
* `nsAttr`, `nsSave`, `nsCanvas`, `nsLw` (no spray at all) → crash.
* `abAttr` (16×AB(768)) → `OSPRAY made=16` then crash.

## V691 — per-rung beacons (19:58, seq 2103–2136)

`probes/canvas-uaf/v691.html` — **the decisive run**

| op | spray | last beacon | meaning |
|---|---|---|---|
| `live` | 16×AB(768) **before** the 24 contexts | `MCTX made=24` | crashed while reading `ctx.canvas` during alias search — the ABs had already taken the slot (our own ordering bug) |
| `pureNs` | 16×AB(768) | `R_js`, `R_pure in=true,v=1` | survives |
| `pureAb` | 16×AB(768) | `R_js`, `R_pure` | survives |
| `oneAb` | 1×AB(768) | `R_js`, `R_pure` | survives |
| `gcNs` | 16×AB(768) + 80 000 junk objects | `MCHURN n=80000`, `R_pure` | survives |

Key: `R_pure` = `webkitBackingStorePixelRatio`, which in WK 2.40 is

```cpp
static constexpr float webkitBackingStorePixelRatio() { return 1; }
```

so it never reads the impl. It survives → the JS wrapper still resolves, the
generated getter still runs, the engine is fine.

The **very next** rung in every op was `ctx.lineWidth = 0`, which per source

```cpp
void CanvasRenderingContext2DBase::setLineWidth(double width) {
    if (!(std::isfinite(width) && width > 0)) return;   // line 523
```

returns before touching state, and whose generated setter only reads one bool
(`hasActiveInspectorCanvasCallTracer()`, a plain `bool` member,
`CanvasRenderingContext.h:87`). It crashed in all four non-live ops.

**Conclusion:** the first *byte read inside the freed object* faults. While the
slot is free its page is not readable (decommitted/protected), which is why
"any method call crashes" and why no value ever leaks out of the freed object.
Crash is therefore a clean **reclaim detector**.

## Allocator facts pulled from WK 2.40 to explain the above

* `CanvasRenderingContext` is `WTF_MAKE_ISO_ALLOCATED_IMPL` (`CanvasRenderingContext.cpp:49`).
* `Source/WTF/wtf/PlatformUse.h:359-360` → `USE_ISO_MALLOC` defaults to **1**
  whenever bmalloc is used. With `USE_ISO_MALLOC=1`,
  `WTF_MAKE_ISO_ALLOCATED` = `MAKE_BISO_MALLOCED` → **per-type isoheap**.
  (The old "isoheap is off on PlayStation (BPlatform.h:341)" note is wrong:
  that line is only the `BUSE_LIBPAS` block; there is no ISOHEAP `#define`
  there, and `USE_ISO_MALLOC` wins.)
* `ArrayBuffer` data: `ArrayBufferContents::tryAllocate` → `Gigacage::tryMalloc`
  → with Gigacage disabled → `FastMalloc::tryMalloc(size)` (plain fastMalloc,
  no alignment override). So an AB *can* share bmalloc size classes with
  WebCore objects — but never with an iso-allocated type unless the empty
  isoheap page is handed back to the page-sharing pool.
* `HTMLCanvasElement::getContext` reentrancy window: `m_context` is checked at
  entry, dictionary conversion (which runs the `alpha` getter) happens later.

## V692 — reclaim detector, incremental (2026-11-04, pending on device)

`probes/canvas-uaf/v692.html`

Rungs and why they are safe/meaningful on a dead slot:

| rung | what it does | what it proves |
|---|---|---|
| `pure` | readonly constexpr attribute | wrapper/machinery alive (never fails) |
| `lw0` | `lineWidth = 0` | reads exactly one bool → survives **iff the slot page is mapped again** |
| `attr` | `getContextAttributes()` | copies `m_settings` (value types, no pointer deref) → content probe once readable |

Ops:

1. `mix` — for each of `712, 768, 704, 720, 736, 752, 784, 800, 896, 1024`
   spray 40 zero-filled `ArrayBuffer`s, then `lw0`, logging `MSPRAY sz=…` and
   `R_lw_<i>_<size>`. First surviving index = the size class that reclaimed.
2. `ctl` — no spray, 24 fresh 2d contexts, one `ctx.canvas` read, then the full
   ladder (`pure/lw0/lwset/lwread/attr/save/restore`). Same-type control.
3. `bmp` — 24 `bitmaprenderer` contexts (different C++ type, same family).

Expected outcomes and what each means:

* `mix` survives at some size → isoheap page-sharing is in play; we get a
  controlled-content reclaim (zero bytes) and can move to crafting a fake
  `m_stateStack`.
* `mix` crashes at index 0..9 → plain fastMalloc can never reach the slot →
  isoheap is effectively strict on 14.20 → only same-type reclaim is available
  → the UAF is not usable as a memory-corruption primitive via spraying.
* `ctl` must survive (regression check on the reclaim machinery).
* `bmp` tells us whether cross-type reclaim inside the canvas family works.

## V692 — reclaim detector, incremental (2026-11-04 20:04, seq 2138–2161)

`probes/canvas-uaf/v692.html`

| op | result | meaning |
|---|---|---|
| `mix` | `R_pure`, `MSPRAY sz=712,n=40` → **crash** at `R_lw_0_712` | 40×`ArrayBuffer(712)` did **not** map the slot; run stops at the first size by design, so only 712 was tested |
| `ctl` | `MCTX made=24`, `MHIT hit=5,who=1`, `R_lw0 ok`, `R_lwset ok`, `R_lwread 42`, `R_attr`, `R_save ok`, `R_restore ok`, `OSTEP` | same-type reclaim is 100 % reliable and the whole ladder works on the aliased context |
| `bmp` | `MCTX bmpMade=24`, `R_pure` → **crash** | 24 `bitmaprenderer` contexts did not map the slot |

Notes:

* `MHIT hit=5`: the stale 2D wrapper now aliases the 5th fresh context; `lineWidth`
  written through the stale wrapper is read back as 42. Full functional alias.
* `R_attr alpha=undefined` is **correct**, not a bug: in WK 2.40 the IDL
  (`CanvasRenderingContext2DSettings.idl`) has `// FIXME: Add support for
  'alpha'.` and the member commented out. Only `desynchronized` and
  `colorSpace` exist → use those as the content oracle.
* `bmp` crash confirms the `bitmaprenderer` context is in a different pool/size
  than the 2D context.

Interim conclusion: the freed slot is reachable **only** by another
`CanvasRenderingContext2D`. That is the exact signature of a per-type isoheap
(`USE_ISO_MALLOC=1`, `MAKE_BISO_MALLOCED`), and it means spraying
`ArrayBuffer`/strings cannot fake the object.

## V693 — isoheap verdict with every spray at once (ran 2026-11-04 20:08-20:10, seq 2163-2193)

`probes/canvas-uaf/v693.html`

* `caps` — harmless capability report (no trigger at all): `OffscreenCanvas`,
  `CSS.paintWorklet`, WebGL, `ImageData`, `Path2D`, UA. Needed because
  `OffscreenCanvasRenderingContext2D` may share the 2D context isoheap, which
  would be the only in-family type confusion left.
* `mixall` — 32 ABs × {704,712,720,728,736,752,768,784,896,1024} **plus**
  24 `Text` nodes × lengths {688..760} (a `StringImpl` is a non-iso
  fastMalloc allocation with attacker-chosen bytes, i.e. the best chance to
  land in the 712 class from the general heap), then a single `lw0` probe.
  * `R_lw0` arrives → general heap can reach the slot → kick the sizing phase.
  * crash → only same-type reclaim exists → the UAF is not a spraying target.
* `ctl` — same-type regression control.

### V693 results

`caps` (no trigger, harmless):

```
OffscreenCanvas=undefined  OC2d=na  paintWorklet=0
WebGL=undefined  WebGL2=undefined  ImageBitmap=function  ImageData=function
Path2D=function  DOMMatrix=function  FontFace=function  AudioContext=undefined
ua=Mozilla/5.0 (PlayStation; PlayStation 5/14.20) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15
```

`mixall`: `MAB n=320,bytes=250368` (AB 704..1024) + `MTXT n=240,lens=688..760`
(StringImpl), then `R_pure v=1`, then CRASH before `R_lw0`.

`ctl`: `MCTX made=24`, `MHIT hit=1`, `R_lw0 ok`, `R_lwset ok`, `R_lwread 43`,
`R_save ok`, `OSTEP`. Same-type reclaim still perfect.

### Verdict on the Canvas UAF

* The general heap (bmalloc general heap, via ArrayBuffer data and StringImpl,
  560 allocations spanning every plausible size class 688..1024) CANNOT map the
  freed slot. Only a freshly created CanvasRenderingContext2D can.
* OffscreenCanvas / paint worklet / WebGL are all absent on 14.20, so there is
  no second type in the 2D isoheap family -> no in-family type confusion either.
* While free, the slot page faults on the first byte read (V691: lw0 dies after
  a constexpr-only rung succeeds), so no value can ever be read out of it.

Consequences:

1. No heap info leak and no fake-object reclaim from this bug on 14.20.
2. The only reachable state is two JS wrappers for one live 2D context
   (hit + lwread returns the value we wrote). That is functional aliasing, not
   memory corruption: vtable, m_canvas, state stack and path all belong to the
   new context.
3. The UAF itself stays confirmed and reproducible (V684/V690/V692/V693 ctl),
   so it is recorded as a confirmed but isoheap-isolated bug.

Status: BLOCKED as an exploitation primitive unless a non-2D allocation can be
made to land in a pas_iso_heap page (page-sharing/allocation-shuffle, or a build
without USE_ISO_MALLOC). Remaining long-shot test: drain the isoheap page by
creating and destroying many 2D contexts, then spray ArrayBuffers.

## Pivot check: MetadataTable (2026-11-04)

The user chose to pivot to the MetadataTable OOB plan (p150f / p151a). Verified
against wpewebkit-2.40.0 source before spending any device taps:

* `UnlinkedMetadataTable::finalize()` (UnlinkedMetadataTable.cpp:99-164) still
  accumulates the table size in a 32-bit `unsigned offset`, and
  `link()` (UnlinkedMetadataTableInlines.h:120-135) uses
  `unsigned totalSize` -> the overflow is real in 2.40.
* BUT `CodeBlock::finishCreation` (CodeBlock.cpp:453-456) initializes metadata
  for EVERY instruction:

  ```cpp
  #define INITIALIZE_METADATA(__op) \
      auto bytecode = instruction->as<__op>(); \
      auto& metadata = bytecode.metadata(this); \
      new (&metadata) __op::Metadata { bytecode };
  ```

  `metadata(this)` is `m_metadata->get<OpCall>(instruction.index())`, i.e.
  `buffer + offsetTable + index*112` with no bound, and the placement-new
  writes a full 112-byte struct.

* The wrap only happens when `N * 112 >= 2^32`, so N >= 38,348,816, so the
  writes ALWAYS span N*112 = 4,294,967,296+ bytes = 4.29 GB of contiguous
  virtual space (one touched page per 112 bytes = ~1.05 million pages).
  PS5 cannot back that with physical memory, and finishCreation has no early
  exit. Whatever spray exists, the sweep outruns it and the renderer dies.

Conclusion: p150f's "bait-and-switch compile-time leak" premise cannot hold;
the BLOCKED verdict in docs/bugs/metadatatable-overflow.md is correct. Do not
spend device taps on p150f / p151a.

## V694 - Canvas closure test: deep same-class spray (pending on device)

Last cheap hypothesis for the Canvas UAF: the freed slot may sit on a
`pas_iso_heap` page that libpas decommits when the page becomes empty, and a
large enough allocation burst in the *same size class* may pull that page back
into the general heap (page-sharing).  V692/V693 only sprayed 32-40 buffers per
class, which is usually below the freelist size, so "no reclaim" was not yet
conclusive.

Ops: `deep712` (3000 x ArrayBuffer(712) then lw0), `deep768` (same with 768),
`ctl` (same-type control).  3000 x 712 ~ 2.1 MB, harmless for the renderer.

### V694 results (2026-11-04 20:14-20:16, seq 2194-2215)

| op | result |
|---|---|
| deep712 | `MSPRAY sz=712,n=3000,bytes=2136000`, `R_pure` -> CRASH before `R_lw0` |
| deep768 | `MSPRAY sz=768,n=3000,bytes=2304000`, `R_pure` -> CRASH before `R_lw0` |
| ctl | `MHIT hit=15`, `R_lw0 ok`, `R_lwset ok`, `R_lwread 44`, `R_save ok`, `OSTEP` |

6000 allocations in the two most plausible size classes still cannot map the freed
slot, while a fresh 2D context does it every single run (hit = 1, 5, 8, 15 across
runs). libpas does not hand isoheap pages back to the general heap here.

### FINAL VERDICT - Canvas getContext UAF on 14.20

* CONFIRMED and reproducible (V684/V690/V692/V693/V694 ctl).
* Reachable primitive: two JS wrappers for one live CanvasRenderingContext2D
  (functional aliasing: lineWidth read-back matches what was written).
* NOT reachable: any external reclaim (AB 704..1024, StringImpl 688..760,
  bitmaprenderer), any read of the freed slot (page faults until reclaimed by a
  2D context), any leak, any type confusion (no second type in the 2D isoheap on
  14.20: OffscreenCanvas / paint worklet / WebGL all absent).

=> Closed as an exploitation primitive. Keep as a documented DoS/UAF.

## tee() premise re-check against wpewebkit-2.40.0 (2026-11-04)

Triggered by the pivot search. The documented ReadableStream bugs (#3/#4/#5,
V429/V430/V432) assume this call chain:

  rs.tee() -> C++ ReadableStream::tee()
           -> Detail::SequenceConverter<IDLInterface<ReadableStream>>::convert
           -> ASSERT(results.size() == 2)
           -> results[1]                                        // OOB read on under-yield
           -> InternalReadableStream::fromObject(*results[1].get())  // no type check

Source facts for 2.40.0 (verified by fetching the tagged files):

* Source/WebCore/Modules/streams/ReadableStream.idl:30-45 declares the whole
  interface [Exposed=*, JSBuiltin, ...] and `[NotEnumerable] Object tee();`,
  so tee is a JS builtin, not an IDL/C++ method.
* ReadableStream.js:206-214: `function tee() { ... return @readableStreamTee(this, false); }`
* ReadableStreamInternals.js:385-432: readableStreamTee builds two
  `new @ReadableStream(branchSource)` objects and ends with
  `return [branch1, branch2];` -- a literal array that nothing iterates.
* Source/WebCore/bindings/js/InternalReadableStream.* does not exist in 2.40
  (only InternalWritableStream.cpp/.h are present).
* A C++ ReadableStream::tee() does exist at
  Source/WebCore/bindings/js/ReadableStream.cpp:112-130 and does use
  SequenceConverter + results[1], but it is not reachable from page JS (the
  JS tee is the JSBuiltin above; no caller of the C++ method was found in
  Modules/streams).
* Sourcegraph on current WebKit main shows InternalReadableStream::tee and
  ReadableStream::tee(JSDOMGlobalObject&, bool): the bug write-up was based on
  a 2026-era tree, not on 2.40.0.

Consequence: unless the device build differs from the 2.40 source, V429/V430/V432
cannot be produced by the documented path, and the tee() OOB read / type
confusion / private-name family is absent on 14.20. The old device verdicts are
treated as unverified until V695 settles it.

## V695 - streams premise test (harmless, pending on device)

probes/streams/v695.html, op `iter`:

1. control: `new ReadableStream({start(c){c.close()}}).tee().length` (must be 2)
2. save Array.prototype[Symbol.iterator], replace it with a counting wrapper,
   call tee() on a fresh stream, restore the iterator in finally
3. beacon ITER with fired, pairLen, b1, b2, err

Verdict:
* fired=0 -> tee() is the JS builtin; docs #3/#4/#5 reclassified as not present
  in 2.40 and the streams family is closed.
* fired>=1 -> the engine does consult the iterator on the returned array; only
  then is a grooming probe for the under-yield results[1] read warranted.
