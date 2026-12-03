# PS5 WebKit‑1400 Patch‑Map Differential (14.20)

**Date:** 2026-11-10
**Type:** Static/source analysis. No device probes were run for this document.
**Inputs:** `WebKit_1400.zip` → `WebKit-1400/WebKit-1400/` (source tree) + `WebKit-1400/WebKit-1400-changes.txt` (Sony change list). Upstream confirmation via GitHub commit/PR pages and Bugzilla.
**Scope:** use Sony's own backport list as a differential signal — *what they patched* tells us which code paths they consider security/crash relevant; *what they did not patch* in the same window is the interesting surface.

> This document is deliberately conservative. Nothing here is a confirmed vulnerability on hardware. Item **P1** is the first post‑base, non‑Canvas, non‑APNG candidate with a plausible memory‑corruption primitive; it is still **source‑only**.

---

## 0) Answer up front

1. The bundle's change list is a **maintenance history**, not a security advisory. It mixes PlayStation port bring‑up, test‑expectation churn, and a small number of upstream crash/security backports.
2. The source tree is **older than its `Version.xcconfig`** suggests. It is a pre‑April‑2024 tree (`616.1.27.211.1` is a rebased/overridden version string). Treat it as a ~Safari 17.0‑era snapshot.
3. The **last security‑relevant backport is 2026‑08‑29** (BMP RLE24 OOB read). Several sibling fuzz fixes in the *same upstream window* (`2026‑08‑20` → `2026‑09‑04`) were **not** backported and the vulnerable code is byte‑present in the tree.
4. The highest‑value new lane is **P1: `WEBPImageDecoder::applyPostProcessing()` heap OOB write** when a WebP frame is larger than the declared canvas. It is non‑Canvas, non‑APNG, `USE_WEBP` is ON on this port, the in‑tree decoder is compiled, and the guarding `ASSERT_WITH_SECURITY_IMPLICATION` is compiled out in release.
5. The SMIL F1 and SVG `animateMotion` F8 findings from the 2026‑10 audit do **not** survive this pass; see `docs/SMIL_F1_RECHECK_14.20.md` and §7 here.

---

## 1) Provenance and what the change list actually is

`WebKit-1400-changes.txt` (326,372 bytes, 5,530 lines) opens with:

```
========================================================================
Copyright (C) 2026 Sony Interactive Entertainment Inc.

The following list shows change modified by Sony Interactive Entertainment Inc.

NOTE:
A, M, D mean:
  A: Added
  M: Modified
  D: Deleted
========================================================================
```

Each block is `[commit date]` followed by `A|M|D <path>` lines. There are **no commit messages, no upstream SHAs, and no CVE references**. Dates are Sony‑local commit offsets, not upstream authorship dates.

Consequences for research:

- We cannot attribute a block to an upstream fix from the list alone. Attribution requires matching the *files* and *test names* to upstream commits.
- The list is **not exhaustive** for the shipped binary: it describes the OSS drop, not necessarily every patch Sony applied to the firmware build. Absence from the list is evidence, not proof.
- The 2023 bulk is dominated by the initial import/port history and test‑expectation churn, so raw block counts overstate "security work".

---

## 2) Base‑tree dating (do not trust `Version.xcconfig`)

`Configurations/Version.xcconfig` says:

```
MAJOR_VERSION = 616;
MINOR_VERSION = 1;
TINY_VERSION = 27;
MICRO_VERSION = 211;
NANO_VERSION = 1;
→ FULL_VERSION = 616.1.27.211.1
```

That string would place the tree far later than its code. Source fingerprints contradict it:

| Fingerprint | Upstream commit | Date | Present in this tree? | Evidence |
|---|---|---|---|---|
| `animateMotion` `keyPoints` / `keyTimes` spec change | `fcaf70699852` (277450@main), bug 272602 | 2024‑04‑12 | **No** | `SVGAnimationElement::updateAnimation()` lacks the `animateMotion` `Path` exception; `keyTimes()` still uses the pre‑change size logic |
| `keyPoints="0"` OOB fix (regression from 277450) | `53e67f679530` (278212@main), bug 272929 | 2024‑05‑01 | **No** | Consequence of the above: the regression it fixes was never introduced here |
| Smart‑pointer / `CheckedPtr` pass | `2f2b5910` (reported earlier, not re‑verified this pass) | 2024‑02 | Reported absent | See `docs/WK1400_SOURCE_AUDIT.md` note |

**Working conclusion:** the tree is a **pre‑April‑2024** snapshot (Safari 17.0 / late‑2023 vintage) with a rebased version string. Every upstream fix dated **after ~2024‑05** that has not been explicitly backported should be assumed absent unless verified. This is what makes §6 a productive hunting ground.

---

## 3) Aggregate statistics (recomputed from the change list)

| Metric | Value |
|---|---|
| Change blocks ("commits") | **894** |
| File entries (`A/M/D` lines) | **4,067** |
| `Source/` entries | **1,577** |
| Distinct `Source/` files | **1,058** |
| Newest block | `Sat Aug 29 19:03:50 2026 +0530` |
| Oldest block | `Mon Jul 10 08:11:06 2023 -0700` |
| Median entries/block | 2023: 1 · 2024: 1 · 2025: 2 · 2026: 3.5 |

Blocks per year (Sony dates):

| Year | Blocks | Character |
|---|---|---|
| 2023 | 754 | Initial import + port bring‑up + expectation churn |
| 2024 | 100 | Port/media/platform work |
| 2025 | 36 | Small local fixes, a few upstream backports |
| 2026 | 4 | Crash/security backports + port fixes |

Largest single block: **2023‑10‑31, 941 entries**, of which 939 are `LayoutTests/platform/playstation-ps4|ps5/...` expected‑output updates. It is test churn, not code.

`Source/` entries by component:

| Component | Entries |
|---|---|
| WebCore | 702 |
| WebKit | 548 |
| JavaScriptCore | 187 |
| WTF | 58 |
| ThirdParty | 34 |
| cmake | 14 |
| WebDriver | 12 |
| bmalloc | 11 |
| WebKitLegacy | 6 |
| WebInspectorUI | 3 |
| WebGPU | 2 |

---

## 4) Where the changes land (WebCore)

| WebCore subdir | Entries | Notes |
|---|---|---|
| `platform` | 240 | Media, graphics, network, SQLite, Playstation backends |
| `accessibility` | 75 | Port enablement |
| `page` | 65 | Focus/overlay/PlayStation page glue |
| `Modules` | 60 | IndexedDB, file system, media |
| `loader` | 52 | CSP / multipart / ping |
| `rendering` | 46 | Playstation rendering fixes |
| `html` | 45 | Media, canvas, DOMURL |
| `dom` | 22 | `Document` lifetime, weak sets |
| `style` | 15 | |
| `css` | 12 | Font face, nested style depth |
| `workers` | 12 | |
| `PAL` | 10 | |
| `editing` | 9 | |
| `testing` | 8 | Internals helpers |
| `bindings` | 6 | |
| `layout` | 6 | |
| `animation` | 6 | **Web Animations**, not SVG SMIL |
| `xml` | 4 | XHR / parser reparent |
| `svg` | 4 (3 files) | `SVGStyleElement.h`, `SVGImage.cpp`, `SVGImageClients.h` |
| `PlatformPlayStation.cmake` | 2 | |
| `inspector` | 1 | |
| `crypto` | 1 | |
| `fileapi` | 1 | |

Subdirectories with **zero** entries (the differential surface): `svg/animation`, `svg/properties`, `history`, `contentextensions`, `cssjit`, `display`, `domjit`, `mathml`, `plugins`, `storage`, `worklets`, plus `Modules/encryptedmedia` and `Modules/web-locks`.

Some of those are irrelevant because the port disables the feature (`ENABLE_MATHML OFF`). Others are simply unaudited by Sony — which is not the same as safe.

---

## 5) Port feature flags that gate reachability

From `Source/cmake/OptionsPlayStation.cmake`:

| Flag | Value | Relevance |
|---|---|---|
| `ENABLE_JIT` / `ENABLE_DFG_JIT` / `ENABLE_FTL_JIT` | **OFF** | LLInt‑only JSC; eliminates most JIT‑only bug classes |
| `ENABLE_GPU_PROCESS` | **OFF** | No GPU process boundary for WebGL/canvas |
| `ENABLE_WEBGL` | **OFF** | WebGL surface unavailable |
| `ENABLE_MATHML` | **OFF** | MathML surface unavailable |
| `ENABLE_XSLT` | **OFF** | |
| `ENABLE_WEB_AUDIO` | **OFF** | |
| `ENABLE_WEB_CODECS` | OFF (default) | |
| `ENABLE_WEB_RTC` | OFF (default) | |
| `ENABLE_SPEECH_SYNTHESIS` | OFF (default) | |
| `ENABLE_SERVICE_WORKER` | `${ENABLE_EXPERIMENTAL_FEATURES}` | likely OFF in retail |
| `ENABLE_LAYER_BASED_SVG_ENGINE` | `${ENABLE_EXPERIMENTAL_FEATURES}` | legacy SVG renderer in retail |
| `ENABLE_AVIF` / `USE_AVIF` | **OFF** | AVIF decoder path out |
| `USE_JPEGXL` | **OFF** | JPEG XL decoder path out |
| `USE_WEBP` | **ON** | **in‑tree `WEBPImageDecoder.cpp` is live** |
| `USE_CAIRO` | **ON** | `ImageBackingStoreCairo.cpp` is the backing store |
| `USE_FREETYPE` / `USE_HARFBUZZ` | **ON** | |
| `USE_OPENSSL` | **ON** | |
| `USE_TEXTURE_MAPPER` / `USE_TEXTURE_MAPPER_GL` | **ON** | |
| `USE_LCMS` | not set by the port | PNG ICC transform path compiled out |
| SVG SMIL | always on | no `ENABLE_SVG_ANIMATION` flag exists |
| `ENABLE_MEDIA_SOURCE`, `ENABLE_ENCRYPTED_MEDIA` | forced **ON** if `MEDIAPLAYER_API_VERSION` major ≥ 2 | EME reachability depends on the CDM, not just the flag |

`Source/WebCore/platform/ImageDecoders.cmake` compiles **all** non‑Cocoa decoders unconditionally into `WebCore_SOURCES` (AVIF, BMP, GIF, ICO, JPEG, JPEG2000, JPEG XL, PNG, WebP). `USE_*` flags mainly gate libraries and `ImageDecoder::create` branches. On a non‑Cocoa port, the in‑tree decoders are the ones actually used.

---

## 6) Post‑base omissions: the real differential

The last security‑relevant block in Sony's list is **2026‑08‑29** and backports upstream `e269e1967d` ("Out‑of‑bounds read in BMP RLE24 absolute‑mode decoding"). The tree's `BMPImageReader::processRLEData()`/`processNonRLEData()` logic matches post‑fix upstream main, so that backport is complete.

What matters is what landed *around* it upstream and was **not** backported. The vulnerable code for each item below is present in this tree (verified by source read).

### P1 — `WEBPImageDecoder::applyPostProcessing()` heap OOB write (top candidate)

> **⛔ CLOSED 2026-11-11 — NOT REACHABLE on 14.20 (device-confirmed).** P1A ran once on
> 14.20: the out-of-canvas crafted asset fails to load (`onerror`) while the in-canvas
> control decodes exactly as predicted (64×124, in=3969, over=0, ×3). libwebp's demux
> has rejected any ANMF frame exceeding the canvas since 2013-07-02 (`f5fbdee0ba`,
> `CheckFrameBounds`), so the frame/clip mismatch this bug needs can never be
> established through the image pipeline. Stage 3 cancelled; the asset below is
> retained for the record. Evidence: `results/beacon-logs/p1a-device-run1-2026-11-10.txt`,
> closure banner in `docs/P1_WEBP_OOB_WRITE_14.20.md`, entry in `docs/DEAD_ENDS.md`.
> Upstream corollary: the fix's own regression test passes vacuously (its asset is
> demux-rejected; `naturalWidth` is 0 and the guarded draw never runs).

**Upstream:** `3f8ee96594` (320155@main), bug **321749**, 2026‑08‑31, *"[non-cocoa][fuzz] OOB write in AVIF/WebP/JPEG XL"*.

**Present code:** `Source/WebCore/platform/image-decoders/webp/WEBPImageDecoder.cpp:260‑288`

```cpp
const IntRect& frameRect = buffer.backingStore()->frameRect();   // clipped to canvas (initFrameBuffer:232)
ASSERT_WITH_SECURITY_IMPLICATION(decodedWidth == frameRect.width());
ASSERT_WITH_SECURITY_IMPLICATION(decodedHeight <= frameRect.height()); // compiled out in release
...
for (int y = 0; y < decodedHeight; y++) {
    const int canvasY = top + y;
    for (int x = 0; x < decodedWidth; x++) {
        const int canvasX = left + x;
        auto* address = buffer.backingStore()->pixelAt(canvasX, canvasY);   // OOB write when the decoded frame exceeds the clipped rect
        uint8_t* pixel = decoderBuffer.u.RGBA.rgba + (y * frameRect.width() + x) * sizeof(uint32_t); // wrong stride; source read stays in bounds
```

`initFrameBuffer()` intersects the frame rect with the canvas (`WEBPImageDecoder.cpp:229‑232`), but libwebp decodes at the frame's own `webpFrame.width/height`. If the container's VP8X canvas is smaller than an ANMF frame, `decodedWidth` exceeds `frameRect.width()` and the **destination write** runs past the frame buffer. The **source read** stays in bounds — `(Fh−1)·W + Fw−1 ≤ Fw·Fh−1` — but it uses the clipped width as stride, so the copied pixels are scrambled. That mismatch is exactly what makes the safe stage‑2 differential possible. Upstream's own test is a 63×63 ten‑frame WebP whose VP8X canvas says 32×32, and the fix was to clamp the copy.

**Why it applies here:**

- `USE_WEBP ON` (`OptionsPlayStation.cmake:336`); `WEBPImageDecoder.cpp` is in `WebCore_SOURCES`; the port is non‑Cocoa, so this is the live decoder.
- `ASSERT_WITH_SECURITY_IMPLICATION` is an ASSERT and compiles out in the release build (`NDEBUG`, already documented in the 2026‑10 audit).
- Reachable from content: a plain animated `<img src=…webp>` that is drawn decodes frames; the fix's own LayoutTest is a normal `<img>` + `drawImage`.
- The corruption is a **write** into the frame backing store (heap), not just a crash, which is why it outranks the null‑deref items.

**Caveats:** the overwrite offset is bounded by the frame/canvas size mismatch and the written values come from decoded pixel data; turning it into a controlled primitive needs work. Treat as "OOB write available, control unproven".

**Deep dive:** `docs/P1_WEBP_OOB_WRITE_14.20.md` (exact geometry, overshoot sizes, the safe stage-2 misindex probe in `probes/webp/`, and the reasons P1 could still be falsified).

### P2 — GIF frame rect can go negative

**Upstream:** `e513b5fcd8` (320531@main), bug **321752**, 2026‑09‑04, *"[non-cocoa][fuzz] GIF image decoder should not have negative width/height"*.

**Present code:** `GIFImageDecoder.cpp:414‑418`

```cpp
if (frameRect.maxX() > size().width())
    frameRect.setWidth(size().width() - frameContext->xOffset);
if (frameRect.maxY() > size().height())
    frameRect.setHeight(size().height() - frameContext->yOffset);
```

A later frame's offset can exceed the logical screen (the screen size is only published for frame 0), so `width - xOffset` goes negative. Upstream replaced both subtractions with `frameRect.intersect(IntRect(IntPoint(), size()))`.

**Status:** code is present and unfixed. `ImageBackingStore::setFrameRect()` only stores the rect and its `ASSERT(inBounds())` is compiled out; downstream `clearRect`/`fillRect`/`repeatFirstRow` all start with `rect.isEmpty() || !inBounds(rect)` and return for a negative rect, so the direct write path is not obvious. Upstream tagged it `[fuzz]` and the test asserts the web process survives, so a crash was observed, but the mechanism is **not** established here. Classify as "needs mechanism analysis; do not claim memory corruption yet".

> **⛔ CLOSED 2026-11-11 — INERT on 14.20 (source trace).** `IntSize::isEmpty()` is
> `m_width <= 0 || m_height <= 0` (`graphics/IntSize.h:78`), so the negative rect **is
> empty** and every write consumer (`clearRect`/`fillRect`/`repeatFirstRow`,
> `ImageBackingStore.h:92-122`) returns before writing. The GIF pixel writer
> (`haveDecodedRow`, `GIFImageDecoder.cpp:203-264`) never reads the rect — it clamps to
> `size()` and bails on `xEnd <= xBegin`. `ImageBackingStore::image()` (Cairo) uses
> `size()` only. Read-side `contains()` uses are false for negative rects → rendering
> only. JPEG2000's loop consumer is `#if USE(OPENJPEG)` — not set for this port. Full
> trace: `docs/P2_P3_CLOSURE_14.20.md` §1. Upstream's fuzzer crash was most plausibly
> the adjacent P3 deref (§2.1), not the rect itself. No device probe needed; none built.

### P3 — Evicted frame / unparsed frame dereferences and OOB frame index

**Upstream:** `24545f4fcb` (320102@main), bug **321756**, 2026‑08‑29, *"[non-cocoa][fuzz] Frame cache evicted or unparsed frames dereferenced"*.

Bundle of independent fixes:

| Decoder | Pre‑fix code in this tree | Consequence |
|---|---|---|
| GIF | `GIFImageDecoder.cpp:306` unconditional `prevBuffer->backingStore()->frameRect()` after an evicted frame | null deref (DoS) |
| GIF | `GIFImageDecoder.cpp:388` `ASSERT(prevBuffer->isComplete())` compiled out, then `*prevBuffer->backingStore()` guarded only in some branches (line 397 unguarded) | null deref |
| ICO | `ICOImageDecoder.cpp:216` `m_frameBufferCache[index] = *m_pngDecoders[index]->frameBufferAtIndex(0);` with no null check | null deref before the sub‑PNG header is parsed (partial load) |
| WebP | `WEBPImageDecoder.cpp:84‑86` `decode()` then `return &m_frameBufferCache[index];` with no bounds re‑check; `decode()` returns early on `failed()`/`!demuxer` leaving the cache untouched | **OOB vector index** (not just null) |
| PNG | `PNGImageDecoder.cpp:597‑600` stores `m_frameCount` *before* validating it (up to `PNG_UINT_31_MAX`); `:789/:798/:873` unguarded backing‑store derefs | huge `frameCount()` + null derefs |
| JPEG XL | `JPEGXLImageDecoder.cpp` `clearDecodedPixelDataIfNeeded()` iterator not clamped | out‑of‑range iterator (JPEG XL disabled here) |

Non‑APNG, non‑Canvas parts applicable to this port: **GIF null deref**, **ICO null deref**, **WebP OOB index**. The WebP OOB index is only reachable while the decoder is in a failed/partial state; `BitmapImageSource` normally stops asking after an error, so its content reachability is weaker than P1. The PNG/APNG parts are under the APNG stop rule (see §7).

> **⛔ CLOSED 2026-11-11 — all four applicable parts present in-tree, all crash-class (no memory-corruption claim).** Mechanisms verified against the 1400 bundle (see `docs/P2_P3_CLOSURE_14.20.md` §2):
> - **GIF** `:306` + `:397` — unguarded `prevBuffer->backingStore()` derefs (fix = null guards). Eviction driver exists (`BitmapImage.cpp:94` → `ImageSource::clearFrameBufferCache`) but needs specific timing/race → null-deref DoS.
> - **ICO** `:216` — `*frameBufferAtIndex(0)` with no null check; with `ENABLE(APNG)` default-on (`PlatformEnable.h:179`), PNG's sub-decoder returns `nullptr` until its header parses → deterministic null-deref on a trickle-fed ICO-with-PNG.
> - **WebP** `:86` — post-decode `&m_frameBufferCache[index]` with no size re-check; failed re-parse (demux rejection) + stale `m_frameCount` ⇒ OOB vector index (wild-read DoS; also unlocked in this tree).
> Disposition: **no device probes** — crash-class only, and a crash proves nothing beyond the source argument (policy in `docs/P2_CONFIRMATION_PLAN.md`). Decoder lane P1–P3 fully dispositioned.

### P4 — PNG ICC transform OOB write — **not applicable**

**Upstream:** `5b391e6d3b` (319524@main), 2026‑08‑20, *"Out‑of‑bounds write in PNGImageDecoder::frameComplete() ICC transform"*.
Passes `rect.maxX()` instead of `rect.width()` to `cmsDoTransform`, overflowing rows for animated PNGs with an RGB `iCCP` chunk. The code is `#if USE(LCMS)`; PlayStation does not set `USE_LCMS`, so the path is compiled out. Upstream lists GTK/WPE as affected.

### P5 — APNG hidden default image OOB read (bug 321753) — **re-opened under V991 (operator-approved)**

**Upstream:** `56c0a88ac8`, 2026‑09‑01, *"[non-cocoa][fuzz] OOB read in APNG with hidden default image"* — commit body carries `https://bugs.webkit.org/show_bug.cgi?id=321753`. **Correction (2026-11-12): this is the SAME bug as the closed 321753 branch, not a different one.** The earlier note in this section was wrong; the fix commit and the confirmed on-device class are identical. It post-dates Sony's last security-relevant backport (2026-08-29), so it is unpatched in the 14.20 tree.

**Confirmed base code** (`WebKit-7615.1.14.12`, `PNGImageDecoder.cpp` `rowAvailable`):

- `m_currentFrame == 0` for a hidden-default-image APNG, so the `if (PNG_INTERLACE_ADAM7 == ... || m_currentFrame)` branch does **not** create an interlace buffer; `row = rowBuffer` is libpng's own row.
- `int width = size().width()` is the **canvas** width, not the frame width, and `destRow = pixelAt(0, rowIndex)` ignores `m_xOffset/m_yOffset`.
- For RGB frames the loop forces `0xFF000000 | r<<16 | g<<8 | b`, i.e. every over-read byte becomes an **opaque** pixel.

**Official reproducer** (`LayoutTests/fast/images/resources/apng-hidden-first-frame-narrow.png`, 64×1 canvas, 1×1 frame, first `fcTL` after `IDAT`): the loop reads 64 pixels (192 B) from a 3-byte libpng row → 189-byte heap over-read, all of it visible through `drawImage` + `getImageData`.

**Fix content** (`56c0a88ac8`): splits `rowAvailable` (canvas) from `frameRowAvailable` (frame), always keeps a canvas-stride interlace buffer, clamps `width = min(size().width(), png_get_image_width(...))`, paints only `frameRect` at the fcTL offset, and zeroes the interlace buffer per frame. Fixed decoder therefore leaves `x>=1` at the **hidden default image's** colour (frame 0 still holds the default image; the fix only repaints the 1×1 rect).

**V991 oracle (official semantics + a stronger signal):** pixel 0 must be `ff0000`; every `x>=1` must be uniform *and* equal to the default image's colour (`404040`). `rest != 404040` is conclusive because a correct decoder cannot paint anything but the 1×1 frame there. Controls: plain-black 64×1, plain-gray 64×1, visible-default APNG 64×1.

**Gate (operator-approved 2026-11-12):** `probes/canvas-uaf/v991-apng-official.html` (read-only; no forge/deref/spray/scan), 3 loads with distinct `cb=`. Analyzer: `tools/analyze_v991.py`.

### P6 — BMP `biHeight == INT32_MIN` — present, but not memory‑corrupting

**Upstream:** `3a311fd2cd` (266085@main), bug 259033, 2023‑07‑15, *"Fix integer overflow (-INT_MIN) in BMPImageReader::readInfoHeader"*. This is **older** than the base and was never backported.

Source trace in this tree:

- `readInfoHeader()` (`BMPImageReader.cpp:262‑265`) does `m_infoHeader.biHeight = -m_infoHeader.biHeight` without the `INT32_MIN` guard → signed‑overflow UB.
- The result stays negative, so `isInfoHeaderValid()` does **not** reject it (it checks `!biHeight` and `biHeight >= 1 << 16`).
- `processInfoHeader()` then calls `m_parent->setSize(IntSize(width, height))` → `ScalableImageDecoder::setSize()` → `ImageBackingStore::isOverSize()`, which computes `(unsigned long long)width * (unsigned long long)height`; the negative height becomes a huge unsigned value and the call fails.
- `setSize()` returning false makes `processInfoHeader()` fail before any pixel decode.

**Verdict:** UB/UBSan finding, not an exploitable memory‑corruption path on this tree. Documented so it is not re‑investigated as a candidate.

---

## 7) Cross‑check against the 2026‑10 re‑entrancy audit (F1–F10)

`docs/analysis/WEBKIT-REENTRANCY-AUDIT-2026-10.md` predates the base‑dating work and contains two claims that do not survive a source re‑read.

| Finding | Audit claim | This pass |
|---|---|---|
| **F1** SMIL schedule‑table UAF | CONFIRMED, exploit via DOM removal | **Invalid trigger** — `SVGElement::removedFromAncestor` → `takeReferencingElements()` → `clearTarget()` → `setTargetElement(nullptr)` → `unschedule()` cleans the entry while `m_targetElement` is still valid. Raw‑pointer storage is real but is hardening, not a reachable UAF. See `docs/SMIL_F1_RECHECK_14.20.md`. |
| **F2** null callback (TreeWalker/NodeIterator) | CONFIRMED | DoS / null deref class only; upstream fix not in the map. Low value. |
| **F3/F4** `Range` live end container | CONFIRMED | Document‑structure correctness, not memory corruption. Not in the map. |
| **F5** `MediaKeySession::load()` | CONFIRMED | Needs a CDM; EME is forced ON only if `MEDIAPLAYER_API_VERSION` major ≥ 2 and the CDM behaves. Unverified on retail. |
| **F6** `MutationObserver` weak ref | CONFIRMED | `RELEASE_ASSERT` path; assertions in release are limited to `RELEASE_ASSERT`, impact is DoS‑leaning. |
| **F7** `TreeWalker.currentNode` GC root | CONFIRMED | Wrapper liveness; weak exploitability. Upstream test exists (`7e8fd0583ea4`, 2026‑04‑23). |
| **F8** `animateMotion keyPoints="0"` OOB | CONFIRMED | **Not applicable** — the bug is a regression introduced by `277450@main` (2024‑04‑12); this tree predates it and retains the pre‑change size check. |
| **F9/F10** SMIL freeze / media event loop | CONFIRMED | DoS only. |

The audit's method ("find a later upstream fix touching the target file") is sound; its failure mode was not checking whether the *base* already contained the prerequisite change. That is exactly the error §2 guards against.

---

## 8) How to use this map next

Ordered, gated:

1. **P1 (WebP OOB write)** — highest value. Before any device work, finish the source argument: confirm `decodedWidth` is attacker‑controlled via ANMF (not clamped by libwebp), confirm the write lands in the canvas backing store allocation, and estimate the maximum overshoot. Then design a **read‑only observation** first (does a crafted WebP change sibling heap contents / crash deterministically at a known page) before attempting any controlled overwrite.
2. **P2 (GIF negative rect)** — cheap source analysis: trace `frameRect` into `ImageBackingStoreCairo::image()` and the compositor to see whether a negative rect can reach a size computation that is not `isEmpty`‑guarded. If it cannot, close it.
3. **P3 non‑APNG parts (WebP OOB index, ICO/GIF null derefs)** — only if P1 stalls; these are DoS‑leaning and reachability is weaker.
4. **Do not** deploy the F1 SMIL probe (`probes/legacy/p493-smil-schedule-uaf.js`) or any derivative; see the SMIL recheck doc.
5. **Do not** re‑open APNG (P5) or Canvas without explicit approval and a new gate.

Gate rules from `docs/P2_CONFIRMATION_PLAN.md` still apply: no address scans that trigger the 14.20 memory dialog, no primitive claim without an evidence artifact, and no "R/W" wording unless a read or write is actually demonstrated.

---

## 9) Limits

- The OSS tree is **not byte‑verified** against the 14.20 firmware binary. Conclusions are "present in the OSS source that covers 14.20", not "present in the shipped dylib".
- Sony's change list may be incomplete; a fix could exist in the firmware without appearing here.
- Upstream fix lists are filtered by relevant subdirectories; other files in the same commits were not audited.
- Reachability statements assume the port uses the in‑tree decoders (true for non‑Cocoa ports) and that `NDEBUG` is on (established in the 2026‑10 audit from `WebKitCommon.cmake`). Neither has been re‑verified on hardware in this pass.
- No PoC for P1 exists yet. Do not cite P1 as a vulnerability until a source‑grounded test or device evidence exists.
