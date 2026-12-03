# P2 / P3 closure — GIF negative rect, GIF/ICO/WebP frame-cache derefs (PS5 14.20)

**Date:** 2026-11-11
**Type:** read-only source trace in the 14.20 OSS tree. **No device probes built or run.**
**Tree used:** `WebKit_1400.zip` (root `WebKit-1400/WebKit-1400/Source/...`, 414,182 entries).
Working extracts for this pass: `WebKit_1400/_p2p3/`.

> **Tree disambiguation (important):** this repo also contains `WebKit-605.1.15/`, a full
> checkout that already contains the upstream fixes (`WEBPImageDecoder.cpp` copy-clamp at
> :284, `GIFImageDecoder.cpp` `frameRect.intersect` at :433). It is a **post-fix reference
> tree**, not the 14.20 base. All line numbers below are from the `WebKit_1400.zip` bundle
> unless a path starts with `WebKit-605.1.15/`.

**Upstream fixes referenced (not in Sony's backport set):**
- P2: `e513b5fcd8` (320531@main), bug 321752, 2026-09-04 — GIF `initFrameBuffer` clamp → `intersect`.
- P3: `24545f4fcb` (320102@main), bug 321756, 2026-08-29 — frame-cache evicted/unparsed derefs.
  Local copies: `results/_upstream_e513b5fcd8.patch`, `results/_upstream_24545f4fcb.patch`.

---

## 1) P2 — GIF negative frame rect: **CLOSED — inert (no memory-unsafe consumer)**

### 1.1 The bug shape (present in-tree)

`GIFImageDecoder::initFrameBuffer()` (`gif/GIFImageDecoder.cpp:414-420`, 1400 bundle):

```cpp
// Make sure the frameRect doesn't extend outside the buffer.
if (frameRect.maxX() > size().width())
    frameRect.setWidth(size().width() - frameContext->xOffset);
if (frameRect.maxY() > size().height())
    frameRect.setHeight(size().height() - frameContext->yOffset);
buffer->backingStore()->setFrameRect(frameRect);
```

A later frame whose `xOffset` (or `yOffset`) already exceeds the logical screen makes the
subtraction negative — e.g. canvas 64 wide, `xOffset = 100` ⇒ width `= 64 - 100 = -36` —
and `setFrameRect()` stores it (the `ASSERT(inBounds(frameRect))` at
`graphics/ImageBackingStore.h:80` compiles out in release). Upstream replaced the two
subtractions with `frameRect.intersect(IntRect(IntPoint(), size()))`.

### 1.2 Every consumer of the stored rect is guarded in this tree

Complete consumer list (`frameRect()` hits under `platform/graphics` + `platform/image-decoders`,
zip-wide scan, `results/_frameRect_consumers_1400.txt`, 12 hits):

| Consumer | Negative-rect behaviour in the 1400 tree |
|---|---|
| `ImageBackingStore::clearRect` (`ImageBackingStore.h:92-95`) | `if (rect.isEmpty() \|\| !inBounds(rect)) return;` — **`IntSize::isEmpty()` is `m_width <= 0 \|\| m_height <= 0`** (`graphics/IntSize.h:78`), so a negative-width/height rect is *empty* and the write never happens. |
| `ImageBackingStore::fillRect` (`:105-108`) | same guard → no write. |
| `ImageBackingStore::repeatFirstRow` (`:119-122`) | same guard → no write. |
| `GIFImageDecoder::haveDecodedRow` (`gif/GIFImageDecoder.cpp:203-264`) — the actual GIF pixel writer | **never reads `frameRect()`**. It clamps `xEnd = min(xOffset+width, size().width())`, `yEnd = min(..., size().height())` and bails on `xEnd <= xBegin \|\| yEnd <= yBegin` (:216) before any `pixelAt` (:237). Every write is in-canvas regardless of the stored rect. `repeatFirstRow` gets a positive, in-canvas rect (:261). |
| `GIFImageDecoder::frameComplete` (`:279, :306-307`) | uses the rect only through `IntRect::contains()` — for a negative rect `rect.contains(canvas)` is false (`IntRect.cpp`: `x() <= other.x() && maxX() >= other.maxX() && ...` — the first comparison fails). Only affects the `hasAlpha` decision → rendering, not memory. |
| `GIFImageDecoder::initFrameBuffer` (`:397-408`) | `prevRect` feeds `contains()` (false for negative) and `clearRect(prevRect)` (no-op: empty). |
| `ImageBackingStore::image()` (`image-decoders/cairo/ImageBackingStoreCairo.cpp:33-45`) | builds the cairo surface from **`size()` only** — `cairo_image_surface_create_for_data(..., size().width(), size().height(), size().width()*4)`. The frame rect is not involved in drawing. |
| `WEBPImageDecoder.cpp:249, :270` | WebP never stores a negative rect (`initFrameBuffer` intersects, `WEBPImageDecoder.cpp:229-232`); P1 lane closed separately. |
| `PNGImageDecoder.cpp:798/837/864/873` | PNG/APNG lane — under the standing APNG stop rule; noted, not pursued. |
| `JPEG2000ImageDecoder.cpp:503-520` | whole body is `#if USE(OPENJPEG)` (`jpeg2000/JPEG2000ImageDecoder.cpp:29,559`); `OptionsPlayStation.cmake` never sets `USE_OPENJPEG` (only `USE_WEBP ON` at :336, `USE_AVIF OFF` :249, `USE_JPEGXL OFF` :250) → **compiled out on this port**. |

Draw/compositor side: `BitmapImage::draw` sizes from `size()`/`sourceSize`, and the Cairo
native image is the whole-store surface — the frame rect never reaches a size computation
outside the decoder.

### 1.3 Verdict

**P2 closed: the negative frame rect is stored but inert.** In this tree no write path,
size computation, or draw path consumes it; worst case is over-conservative alpha
detection (rendering). `e513b5fcd8` is correctness/hardening for this codebase. Honest
caveat: the crash the upstream fuzzer observed is *not* reproducible through this tree's
consumer set — most plausibly it was the adjacent unguarded `prevBuffer->backingStore()`
derefs that `24545f4fcb` fixed three days earlier for the same eviction machinery (see §2.1),
reached with an off-screen-frame GIF. That does not change the 14.20 verdict: the deref
bug is P3's, and it is crash-class only.

---

## 2) P3 — frame-cache evicted / unparsed derefs (non-APNG parts)

All four items below are present in the 1400 bundle exactly as upstream pre-fix, and all
are **crash-class (null / wild pointer deref), not established memory corruption**.

### 2.1 GIF — two unguarded `prevBuffer->backingStore()` derefs

- `GIFImageDecoder.cpp:306` (`frameComplete`): `IntRect prevRect = prevBuffer->backingStore()->frameRect();` — unguarded. Upstream wraps it in `if (prevBuffer->backingStore())`.
- `GIFImageDecoder.cpp:397` (`initFrameBuffer`, `RestoreToBackground` branch): same unguarded deref, reached before the `:399` contains check. Upstream replaces the compiled-out `ASSERT(prevBuffer->isComplete())` (`:388`) with an early `if (!prevBuffer->backingStore()) return setFailed();`, which protects both branches. (The `Unspecified/DoNotDispose` branch at `:392` is already guarded in-tree.)

Precondition: the previous frame's backing store is gone — evicted by
`GIFImageDecoder::clearFrameBufferCache()` (`:153-201`) or never initialized. The
content-driven eviction driver exists: `BitmapImage::destroyDecodedData()` calls
`m_source->clearFrameBufferCache(m_currentFrame)` (`graphics/BitmapImage.cpp:94`) from the
animation paths (`:474`, `:537`), and `ImageSource::clearFrameBufferCache` forwards to the
decoder (`graphics/ImageSource.cpp:152-157`). GIF's preserve-walk is *designed* to keep
exactly the frame `initFrameBuffer` needs, so a content-only trigger needs specific
timing (partial frame states, `RestoreToPrevious` chains, or the decode/clear race —
notably these 1400 methods run without `assertIsHeld(m_lock)`, which the newer tree adds).
**Class: null-deref DoS. Worth documenting, not worth a device probe** — a crash proves
nothing beyond the source argument (project policy: crash ≠ primitive).

### 2.2 ICO — `*pngDecoder->frameBufferAtIndex(0)` with no null check

`ico/ICOImageDecoder.cpp:216` (1400):

```cpp
m_frameBufferCache[index] = *m_pngDecoders[index]->frameBufferAtIndex(0);
```

- `decodeAtIndex()` runs on **partial** data: `decode()` (`:151-158`) only calls
  `setFailed()` when `allDataReceived`; `ICOImageDecoder::frameBufferAtIndex` (`:96-101`)
  calls `decode(index, false, isAllDataReceived())` during normal progressive loading.
- With `ENABLE(APNG)` — **default-on** in this tree (`WTF/wtf/PlatformEnable.h:178-179`,
  not disabled by `OptionsPlayStation.cmake`; matches the device, where APNG decodes) —
  `PNGImageDecoder::frameBufferAtIndex()` returns **`nullptr`** until the sub-decoder has
  parsed its own header (`png/PNGImageDecoder.cpp:249-251`:
  `if (encodedDataStatus() < SizeAvailable) return nullptr;`).
- So an ICO whose entry embeds a PNG, loaded over a slow/trickled connection, reaches
  `:216` with a null sub-frame on the first frame query after the directory is parsed →
  `*nullptr` copy → **crash (null-deref DoS)**. Upstream `24545f4fcb` returns `false`
  (wait for data) instead of failing.

### 2.3 WebP — OOB vector index in `frameBufferAtIndex`

`webp/WEBPImageDecoder.cpp:73-87` (1400):

```cpp
if (index >= frameCount()) return 0;                       // frameCount() = m_frameCount, stale after failure
if ((m_frameBufferCache.size() > index) && m_frameBufferCache[index].isComplete()) return &m_frameBufferCache[index];
decode(index, isAllDataReceived());
return &m_frameBufferCache[index];                         // ← no size re-check
```

`decode()` bails **before** `m_frameBufferCache.resize(m_frameCount)` when the demuxer now
rejects the file (`:139-142` → `setFailed(); return;`) or the decoder is already failed
(`:129-130`). Sequence that leaves `cache.size() <= index < m_frameCount`:

1. Partial data parses: `parseHeader()` sets `m_frameCount = N` (N ANMF frames visible).
2. More data arrives: `setData` → `parseHeader` re-runs → `WebPDemuxPartial` returns NULL
   for the fuller buffer (any later parse error — including the strict demux rejection of
   an out-of-canvas ANMF frame, cf. the P1 closure) → `setFailed()`; `m_frameCount` stays N.
3. Next `frameBufferAtIndex(index)` with `cache.size() <= index < N`: pre-check passes
   (`frameCount()` just returns `m_frameCount`, `WEBPImageDecoder.h:53`), `decode()` bails,
   and `&m_frameBufferCache[index]` is computed **out of bounds**
   (`Vector<ScalableImageDecoderFrame, 1>` — with size 0 the address lands inside/past the
   decoder object's inline storage). The caller then reads `isInvalid()`/`hasBackingStore()`
   on a wild object → crash. **Class: wild-read DoS** (upstream files it as a memory-safety
   fix; realistic exploit value here is low). Reachability requires a failed decoder while
   frame queries continue — progressive loading with continuous drawing makes that plausible;
   `frameBufferAtIndex` in this tree also runs without the decoder lock (added upstream later),
   so the async-decode/setData race is a second route.

### 2.4 Not pursued (standing rules / port flags)

- **PNG parts of `24545f4fcb`** (`m_frameCount` stored before validation at
  `png/PNGImageDecoder.cpp:597-600`; unguarded derefs at `:789/:798/:873`) — APNG lane is
  closed by operator decision; do not re-open without approval.
- **JPEG XL** — `USE_JPEGXL OFF` (`OptionsPlayStation.cmake:250`).

---

## 3) Summary and disposition

| Item | In-tree state | Class | Device action |
|---|---|---|---|
| P2 GIF negative rect | present, stored | **inert** — all consumers guarded (`IntSize::isEmpty() <= 0`) | none — closed |
| P3 GIF `:306` / `:397` | present, unguarded | null-deref DoS (needs eviction timing / race) | none — documented |
| P3 ICO `:216` | present, unguarded | null-deref DoS on partial load (APNG default-on) | none — documented |
| P3 WebP `:86` | present, no re-check | wild-read DoS after failed re-parse; also unlocked race | none — documented |

Nothing here is a confirmed or claimed memory-corruption primitive; all four are
crash-class and Sony's non-backport of `24545f4fcb`/`e513b5fcd8` costs 14.20 only
stability, not exploitability. Per `docs/P2_CONFIRMATION_PLAN.md` (crash ≠ primitive, no
claim without an artifact) we build **no device probes** for these. The decoder lane
(P1–P3) is now fully dispositioned; remaining open lanes are elsewhere (V984 FontFace on
device; APNG/Canvas closed by standing rules).

## 4) Limits

- Static analysis of the OSS bundle; the retail 14.20 dylib is not byte-verified. If Sony
  silently fixed any of these in their own patches, the DoS items simply do not reproduce.
- The upstream fuzzer crash for 321752 was not reproduced from this tree's consumer set
  (§1.3); this does not affect the 14.20 verdict but is recorded for honesty.
- `WebPDemuxPartial` behaviour cited for §2.3 is libwebp's (≥2013-07 `CheckFrameBounds`,
  confirmed during the P1 closure), which is external to the OSS bundle.
