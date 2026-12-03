# P1 — `WEBPImageDecoder::applyPostProcessing()` heap OOB write (PS5 14.20)

**Date:** 2026-11-10 · **Status:** ⛔ **CLOSED 2026-11-11 — NOT REACHABLE on 14.20 (device-confirmed). See "RUN RESULT" below.**
**Type:** Static/source analysis + local asset construction + one device probe (P1A, 2026-11-10 22:32 UTC).
**Inputs:** `WebKit_1400.zip` → `WebKit-1400/WebKit-1400/Source/...`; upstream fix `3f8ee96594` (320155@main), bug 321749; upstream regression asset `awebp-frame-exceeds-canvas.webp`; local `ffprobe` / Pillow / libwebp checks.
**Lane:** post-base decoder bug, non-Canvas, non-APNG. Identified in `docs/PATCH_MAP_1400.md` §6 as P1.

> ## ⛔ RUN RESULT (2026-11-11): CLOSED — NOT REACHABLE on 14.20
>
> The stage-2 probe (P1A) ran once on 14.20 (2026-11-10 22:32 UTC, beacons in
> `results/beacon-logs/p1a-device-run1-2026-11-10.txt`). Result: the crafted
> out-of-canvas asset **fails to load** (`onerror`, i.e. rejected before decode), while
> the in-canvas control decodes **exactly** as predicted (natural 64×124, rows 0–62 =
> 3969 opaque, 0 beyond — three identical draws).
>
> Root cause, source-grounded: libwebp's demuxer has rejected any ANMF frame whose
> rect exceeds the canvas since 2013-07-02 (`f5fbdee0ba`, "demux: stricter image bounds
> check", introduces `CheckFrameBounds`), enforced through `IsValidExtendedFormat` on
> every `WebPDemuxPartial` call. `WEBPImageDecoder::parseHeader()` treats a NULL
> demuxer as `setFailed()` — exactly the device signal. The only structural difference
> between the rejected test asset and the accepted control is the 3-byte VP8X
> canvas-width field (31 vs 63), so the rejection is semantic, not corruption. A local
> Edge oracle (current Blink, post-fix) behaves identically and rejects even upstream's
> own regression asset `awebp-frame-exceeds-canvas.webp`.
>
> Therefore the precondition of the pre-fix misindexed copy — a frame that survives
> demux while being clipped against the canvas — never holds on 14.20, and the OOB
> write is unreachable through the image pipeline. **Stage 3 is cancelled; do not
> deploy any OOB asset.** Everything below is retained as the historical analysis.
> Upstream corollary (in the run-result file): the `3f8ee96594` regression test passes
> vacuously — its own asset is demux-rejected, `naturalWidth` is 0, and the guarded
> `drawImage` never runs.

---

## 0) Verdict

**Source-grounded heap out-of-bounds write, present pre-fix in the 14.20 OSS tree, reachable from ordinary image content (no special API, no JIT, no WebGL).** It is the strongest new candidate since the Canvas branch was downgraded.

What is established (source + file-level evidence):

1. `WEBPImageDecoder::applyPostProcessing()` loops over the **frame's** decoded width/height but indexes the destination with a **canvas-clipped** rect. The two disagree whenever an ANMF frame is larger than the VP8X canvas.
2. `USE_WEBP ON`, the in-tree `WEBPImageDecoder.cpp` is compiled, and the non-Cocoa port selects it by RIFF/WEBP signature. The guarding `ASSERT_WITH_SECURITY_IMPLICATION` compiles out in release.
3. The upstream fix (`3f8ee96594`, bug 321749) is **not** in Sony's backport list and the pre-fix loop bounds are byte-present in this tree.
4. The write is 4-byte-granular, content-controlled (decoded pixel values), and its offset is a bounded function of attacker-chosen canvas/frame geometry. A 1×1 canvas with a 16384×2 frame writes contiguously through a **4-byte allocation and ~64 KiB past it**; widening the canvas makes the overwrite longer without growing the allocation (§4.3).
5. A **safe** observation probe exists that proves the misindexed copy runs without performing any OOB write (assets built, bounds proven, no device run yet).

What is **not** established:

- No device execution of any kind.
- No controlled overwrite, no heap grooming, no primitive, no info leak.
- The OSS tree is not byte-verified against the retail 14.20 dylib.

**Do not cite this as a confirmed vulnerability on hardware until the stage-2 probe (or a crash artifact) exists.**

---

## 1) Bug identity

| | |
|---|---|
| Upstream commit | `3f8ee96594aea46bbe015ea3cb9b69cdf59655e3` (320155@main), 2026-08-31 |
| Bug | WebKit **321749** — *"[non-cocoa][fuzz] OOB write in AVIF/WebP/JPEG XL"* |
| Fix summary | Clamp the copy to the canvas-clipped rect and use the real source stride |
| Regression test | `LayoutTests/fast/images/webp-frame-exceeds-canvas.html` + 948-byte `awebp-frame-exceeds-canvas.webp` |
| Sony list | Last decoder backport is 2026-08-29 (`e269e1967d`, BMP RLE24). `3f8ee96594` (2026-08-31) and its siblings are **absent** |
| Port flags | `USE_WEBP ON` (`Source/cmake/OptionsPlayStation.cmake:336`); decoder in `WebCore_SOURCES` (`Source/WebCore/platform/ImageDecoders.cmake:37`); `USE_AVIF`/`USE_JPEGXL` OFF, `USE_LCMS` unset |
| Tree date | Pre-April-2024 base (see `docs/PATCH_MAP_1400.md` §2), so the 2026 fix cannot be present by accident |

Upstream's own test text:

> An animated WebP whose frames are larger than the canvas the container declares must not write outside the frame buffer. `WEBPImageDecoder` indexes the decoded frame by the canvas-clipped rect while libwebp decodes it at the frame's own size, so the copy is clamped to the clipped rect. Nothing about the result is checked; the test is that the web process survives it.

---

## 2) Pre-fix code in this tree

`Source/WebCore/platform/image-decoders/webp/WEBPImageDecoder.cpp:260-288` (unchanged by any Sony entry):

```cpp
void WEBPImageDecoder::applyPostProcessing(size_t frameIndex, WebPIDecoder* decoder, WebPDecBuffer& decoderBuffer, bool blend)
{
    auto& buffer = m_frameBufferCache[frameIndex];
    int decodedWidth = 0;
    int decodedHeight = 0;
    if (!WebPIDecGetRGB(decoder, &decodedHeight, &decodedWidth, 0, 0))
        return;
    if (decodedHeight <= 0)
        return;

    const IntRect& frameRect = buffer.backingStore()->frameRect();
    ASSERT_WITH_SECURITY_IMPLICATION(decodedWidth == frameRect.width());        // compiled out
    ASSERT_WITH_SECURITY_IMPLICATION(decodedHeight <= frameRect.height());      // compiled out
    const int left = frameRect.x();
    const int top = frameRect.y();

    for (int y = 0; y < decodedHeight; y++) {
        const int canvasY = top + y;
        for (int x = 0; x < decodedWidth; x++) {
            const int canvasX = left + x;
            auto* address = buffer.backingStore()->pixelAt(canvasX, canvasY);   // no bounds check
            uint8_t* pixel = decoderBuffer.u.RGBA.rgba + (y * frameRect.width() + x) * sizeof(uint32_t);
            if (blend && (pixel[3] < 255))
                buffer.backingStore()->blendPixel(address, pixel[0], pixel[1], pixel[2], pixel[3]);
            else
                buffer.backingStore()->setPixel(address, pixel[0], pixel[1], pixel[2], pixel[3]);
        }
    }
}
```

Three source details drive the bug — two for the write, one for the safe probe:

1. **`pixelAt()` only asserts.** `Source/WebCore/platform/graphics/ImageBackingStore.h:133-137`

   ```cpp
   uint32_t* pixelAt(int x, int y) const
   {
       ASSERT(inBounds(IntPoint(x, y)));
       return m_pixelsPtr + y * m_size.width() + x;
   }
   ```

   No clipping, no `empty()` check, no `inBounds()` in release.

2. **The copy is clamped, the loop is not.** `initFrameBuffer()` (`:221-258`) does

   ```cpp
   IntRect frameRect(webpFrame->x_offset, webpFrame->y_offset, webpFrame->width, webpFrame->height);
   frameRect.intersect({ { }, size() });          // canvas-clipped
   ...
   buffer.backingStore()->setFrameRect(frameRect);
   ```

   so `frameRect.width()` is `min(frame width, canvas width - xOffset)`, while `decodedWidth` stays the frame's own width. The two are only equal when the frame already fits.

3. **The source stride is wrong too.** The pre-fix code uses `frameRect.width()` as the *source* stride instead of `decoderBuffer.u.RGBA.stride` (= frame width × 4). The source read stays in bounds:

   ```
   max source index = (decodedHeight-1)*frameRect.width() + decodedWidth-1
                    ≤ (Fh-1)*Fw + Fw-1 = Fw*Fh - 1
   ```

   but the copied pixels are scrambled. This is why a *safe* differential probe is possible (§5).

The decoder buffer itself is sized from the frame, not the canvas (`WEBPImageDecoder.cpp:183-190`):

```cpp
decoderBuffer.u.RGBA.stride = webpFrame.width * sizeof(uint32_t);
decoderBuffer.u.RGBA.size = decoderBuffer.u.RGBA.stride * webpFrame.height;
decoderBuffer.is_external_memory = 1;
auto p = makeUniqueArray<uint8_t>(decoderBuffer.u.RGBA.size);
```

and the frame backing store is sized from the canvas: `buffer.initialize(size(), m_premultiplyAlpha)` → `ImageBackingStore::create(size)` → `Vector<uint8_t>` of `Cw*Ch*4` bytes (`ImageBackingStore.h:57-72`). Two different allocations, two different sizes.

---

## 3) Reachability chain

```
<img src=x.webp> (or CSS background, fetch + drawImage)
  → ScalableImageDecoder::create()            // RIFF/WEBP signature, USE(WEBP) ON
  → WEBPImageDecoder::setData / parseHeader    // m_frameCount, size() = VP8X canvas
  → BitmapImage::draw / frameAtIndex(0)
  → WEBPImageDecoder::decode(0, allDataReceived)
  → decodeFrame(0)                             // external buffer = ANMF frame size
  → WebPIUpdate(frame VP8/VP8L payload)        // libwebp decodes at frame size
  → applyPostProcessing()                      // writes frame-sized copy through canvas-sized rect
  → ImageBackingStore::pixelAt()               // OOB write
```

Content requirements:

- A WebP file whose **VP8X canvas is smaller than at least one ANMF frame**.
- The frame payload must decode (VP8 or VP8L); a complete, well-formed file is fine — this is not a malformed-input-only bug.
- No animation playback needed: drawing frame 0 is enough. Upstream's test is `new Image()` + `drawImage` into a 32×32 canvas, with a note that "loading an image only decodes its header; drawing is what decodes the pixels".

Port facts that keep the chain alive on PS5:

- The port is non-Cocoa, so the in-tree decoder is the live one (`ImageDecoders.cmake` compiles all non-Cocoa decoders unconditionally).
- `ASSERT_WITH_SECURITY_IMPLICATION` is `ASSERT` + security annotation; it compiles out under `NDEBUG` (established in the 2026-10 audit).
- No sandbox boundary between image decode and the WebContent heap: `ENABLE_GPU_PROCESS OFF`, decoding happens in the web process.

---

## 4) The write, dimensioned

### 4.1 Geometry

Let the VP8X canvas be `Cw × Ch`, and an ANMF frame be `Fw × Fh` at offset `(ox, oy)`. After `intersect`:

```
L = ox,               T = oy                  (when the frame overlaps the canvas)
W = min(Fw, Cw - ox), H = min(Fh, Ch - oy)
```

If the frame lies entirely outside, `IntRect::intersect` returns a clean empty rect `(0,0,0,0)` (`IntRect.cpp:63-82`), so `L = T = 0`.

The write loop runs the full frame:

```
index(x,y) = (T + y) * Cw + (L + x),   x ∈ [0,Fw), y ∈ [0,Fh)
max index  = (T + Fh - 1) * Cw + (L + Fw - 1)
```

Buffer holds `Cw * Ch` pixels. Extent past the end:

```
overshoot_bytes = (max index + 1 - Cw*Ch) * 4        (when positive)
```

The write is one 32-bit store per pixel, with the pixel value taken from the frame's own RGBA data — i.e. fully attacker-chosen content.

### 4.2 Upstream's own asset (worst case per byte, small numbers)

`awebp-frame-exceeds-canvas.webp` (948 B, sha256 `ba4623a9…c729a`, verified locally):

- VP8X canvas **32×32** → buffer 1024 px / 4096 B
- 10 ANMF frames, each **63×63** VP8L at (0,0), alpha, blend
- `frameRect` = (0,0,32,32); `decodedWidth/Height` = 63/63
- max index = 62·32 + 62 = **2046** → **4,092 bytes past the end**
- rows 32..62 are wholly out of bounds; row 31 spills from x=32

This is a 948-byte file that reliably performs a ~4 KiB heap overwrite on any unfixed WebKit with WebP enabled. It is public, so no authored PoC is needed.

### 4.3 Larger, still cheap

The writes run contiguously from the start of the canvas buffer up to `(max_index + 1) * 4` bytes. Because the canvas is small, that span is measured from a small allocation — and it is **not** bounded by the decoder buffer size:

| Canvas | Allocation | Frame | Decoder buffer | Writes reach | Past end |
|---|---|---|---|---|---|
| 1×1 | 4 B | 16384×1 | 64 KiB | 65,536 B | 65,532 B |
| 1×1 | 4 B | 16384×2 | 128 KiB | 65,540 B | 65,536 B |
| 1024×1 | 4 KiB | 16384×64 | 4 MiB | 323,584 B | 319,488 B |
| 4096×1 | 16 KiB | 16384×64 | 4 MiB | 1,097,728 B | 1,081,344 B |
| 16384×1 | 64 KiB | 16384×64 | 4 MiB | 4,194,304 B | 4,128,768 B |
| 32768×1 | 128 KiB | 256×16384 | 16 MiB | 2,147,353,600 B | 2,147,225,088 B |

With `Cw = 1` every frame row writes nearly the same `Fw` addresses, so the span stays ≈`Fw` no matter how tall the frame is; widening the canvas turns the overlapping rows into a long contiguous span. The last row is **not** a practical probe — it walks into unmapped memory within the first few MiB — it is there to show that the overwrite length is chosen by the file, not by the decoder buffer size.

Constraints that bound the knob:

- VP8/VP8L dimensions are at most 16384 per side, so `Fw ≤ 16384` and a single frame row is at most 65,536 bytes; the span grows with `(Fh − 1) * Cw` once the canvas is widened.
- Canvas must pass `ImageBackingStore::isOverSize`: side ≤ 32768 (Cairo) and area ≤ 2^29 − 1.
- The decoder allocates `Fw*Fh*4`; that allocation must succeed. The 4 MiB rows above are fine; 1 GiB (16384²) is not a reliable probe.

The interesting shape is therefore **small allocation, small canvas, attacker-controlled contiguous overwrite of tens of KiB to a few MiB**, not "huge frame".

### 4.4 What the overwrite lands in

`ImageBackingStore::setSize()` allocates the pixel buffer as a `Vector<uint8_t>` (FastMalloc/bmalloc, capacity may be rounded up) and wraps it in a `FragmentedSharedBuffer::DataSegment`. The overflow therefore runs into whatever bmalloc placed after that segment. Values are written as `PackedColor::ARGB` 32-bit words (`pixelValue`), so the overwrite pattern is a repeated palette of chosen pixels at a chosen stride — good for corrupting a refcount, a vtable, or a length field if the adjacent object is groomed, but not a self-describing arbitrary write.

The `blend` path (`blend && pixel[3] < 255`) is a **read-modify-write**: it reads the destination 32-bit word (which may be OOB heap) and writes `src·a + dst·(255−a)`. The read value is not returned to script, so this is not an info leak by itself; it does mean a groomed target's existing contents leak into the written value.

---

## 5) Safe observation first (stage 2)

No device work should begin with the 4 KiB overwrite. The pre-fix source-stride bug gives a **non-corrupting** differential signature, because the copy can be made to spill entirely inside the backing store.

Take the same 63×63 frames and rewrite only the VP8X canvas:

| Asset | Canvas | Allocation | `frameRect` | max destination index | In bounds? |
|---|---|---|---|---|---|
| test | 32×124 | 3968 px | (0,0,32,63) | 62·32+62 = 2046 | **yes** (2046 < 3968) |
| control | 64×124 | 7936 px | (0,0,63,63) | 62·64+62 = 4030 | yes, and source width matches |

(`pixelAt()` strides by the **canvas** width, not by `frameRect.width()`; for the test asset the two are both 32, which is why the spill lands on row 63.)

Expected opaque-pixel counts (computed from the real frame data, all-alpha-255):

| Asset | rows 0..62 | rows 63..123 |
|---|---|---|
| test 32×124 | 2016 | **31 vulnerable** / **0 fixed** |
| control 64×124 | 3969 | 0 both |

`row 63` is only reachable through the misindexed spill (`index 2016..2046`), and it is inside the allocation, so the probe proves the pre-fix copy executed with **zero heap corruption**.

Built at `probes/webp/p1a-webp-misindex-signature.html` (not deployed). The page:

- loads both assets with cache-busting,
- checks `naturalWidth/Height` (32×124 / 64×124) to prove the VP8X canvas was parsed,
- draws and counts opaque pixels in rows 0..62 and 63..123, three times,
- beacons `P1A-CASE` / `P1A-VERDICT` with `MISINDEX_PRESENT | NO_MISINDEX | INVALID | UNEXPECTED`.

Acceptance for stage 2:

- `P1A-VERDICT … MISINDEX_PRESENT|sizeOk=1|ctrlIn=3969|craftIn=2016|ctrlOver=0|craftOver=31`
- A control failure (`ctrlIn` ≪ 3969 or `ctrlOver > 0`) invalidates the run; do not interpret it.

What a `MISINDEX_PRESENT` result means: the vulnerable code path executes on 14.20. **It does not mean** OOB was demonstrated, nor that a primitive exists.

---

## 6) Stage 3 (not authorized, not built)

Only after stage 2 passes and the operator approves:

1. Serve the 32×32/63×63 upstream asset (or a 1×1-canvas variant) and draw it once.
2. Observe: page survival + beacon, or a WebContent crash. A crash is a positive signal; survival is not proof of absence (the overwrite may land in slack).
3. Only then consider grooming, and only with a written hypothesis for the adjacent object and a stop rule for each attempt.

Hard rules that carry over:

- No address scans, no heap-base discovery, no memory dialog triggers.
- No "R/W primitive" wording unless a read or write to a chosen object is demonstrated.
- One load per gate; no reload loops.

---

## 7) What could still falsify P1

Ranked by how much damage each would do:

1. **libwebp rejects out-of-canvas frames in WebKit's demux path.** Upstream's own regression test and fix say it does not (the fix exists precisely because the mismatch reaches the copy). `WebPAnimDecoder` *does* validate frame bounds — that is why Pillow and ffmpeg reject the asset — but WebKit uses `WebPDemuxPartial` + raw `WebPIDecoder`, not the animation API. Confidence: high, not device-proven.
2. **The retail build's decoder was patched outside the OSS drop.** Sony's change list is not guaranteed complete. Only stage 2 can settle this.
3. **`BitmapImage::draw` does not copy the full backing store.** Source says it uses `sourceSize`/`sourceRect` from `size()` (`BitmapImage.cpp:169-179`, `:234-330`), not `frameRect`, so row 63 is reachable. Stage 2 tests this directly.
4. **The backing store allocation is much larger than `Cw*Ch*4`** (inline capacity, rounding), swallowing the 4 KiB overwrite. `Vector<uint8_t>` has no inline capacity and `isOverSize` allows only ~2 GiB total; rounding is size-class scale, not 4 KiB. Still, a small overshoot may land in slack — a reason to prefer the 32×32 asset (4 KiB) or a larger variant.
5. **OOM/limits.** A big frame fails allocation and `setFailed()` (the `decoderBuffer.u.RGBA.rgba` null check). Keep frames in the KiB–MiB range.

---

## 8) Limits

- Static analysis + local file construction only; **no PS5 execution**.
- The OSS tree is the best available proxy for 14.20 but is not byte-verified against the retail binary.
- The write-primitive description is a source-level bound. Real heap layout, size-class rounding, and bmalloc behaviour on PS5 are not modelled here.
- The safe probe's expected counts were computed from the decoded VP8L frame (Pillow/libwebp on desktop, all alpha = 255) and from the C loop semantics; they are predictions, not measurements.
- No claim is made about exploitability, reliability, or what object sits after the allocation on 14.20.

---

## 9) Artifacts

| Path | Purpose |
|---|---|
| `probes/webp/p1a-webp-misindex-signature.html` | stage-2 safe observation page (not deployed) |
| `probes/webp/resources/webp-frame-wider-than-canvas.webp` | 32×124 canvas, 63×63 frames; sha256 `5dc1c00b…02a16f` |
| `probes/webp/resources/webp-frame-fits-canvas.webp` | 64×124 control; sha256 `1b71c05f…565810c` |
| `probes/webp/README.md` | probe usage, expectations, stop rules |
| `tools/make_webp_misindex_assets.py` | reproducible asset generator (pinned upstream base) |
| `docs/PATCH_MAP_1400.md` §6 | differential context and sibling candidates |
