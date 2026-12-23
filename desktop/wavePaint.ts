import type { PlaybackChapterMarker } from './shared.js'

const clamp = (n: number, max: number) => Math.min(max, Math.max(0, n))

// One painter per layout effect. Replacing the song, zoom, chapters, region or
// theme starts with an empty history. A moving viewport also needs every bar.
export function wavePainter(
  surface: CanvasRenderingContext2D, span: number, ink: string,
  chapters: readonly PlaybackChapterMarker[], bounds: [number, number] | null,
) {
  // The painter owns one immutable chapter snapshot. Monotone intervals
  // permit a lower bound on ends and an early stop on starts, even with overlap.
  // Preserve input paint order for arbitrary metadata and reversed ranges.
  const ordered = span > 0 && chapters.length >= 16 && chapters.every((item, i) =>
    Number.isFinite(item.start_time) && Number.isFinite(item.end_time)
    && item.start_time <= item.end_time && (i === 0 ||
      chapters[i - 1].start_time <= item.start_time && chapters[i - 1].end_time <= item.end_time))
  // Keep the scratch and destination contexts on the same rendering path.
  // In particular, a GPU-backed image copy can change a readback canvas.
  const attributes = surface.getContextAttributes?.()
  const readback = attributes?.willReadFrequently === true
  let scratch: CanvasRenderingContext2D | null = null
  let fullOnly = false
  let last: {
    width: number, height: number, ratio: number, left: number,
    cursor: number, hover: number | null, amplitudes: readonly number[]
  } | undefined

  return function paint(amplitudes: readonly number[], width: number, height: number, ratio: number,
          left: number, play: number, hover: number | null): void {
    let ctx = surface
    const xAt = (time: number) => (time - left) / span * width
    const cursor = xAt(play)
    const pixels = Math.round(width * ratio), rows = Math.round(height * ratio)
    const resized = ctx.canvas.width !== pixels || ctx.canvas.height !== rows
    if (resized) {
      ctx.canvas.width = pixels
      ctx.canvas.height = rows
    }

    let start = 0, stop = pixels
    if (!fullOnly && !resized && last && last.width === width && last.height === height && last.ratio === ratio
        && last.left === left && last.amplitudes === amplitudes
        && Number.isFinite(last.cursor) && Number.isFinite(cursor)) {
      // Include both previous and current indicator positions plus any bars
      // whose played/unplayed color changed, in either direction.
      let min = width, max = 0
      const include = (x: number) => {
        min = Math.min(min, clamp(x, width))
        max = Math.max(max, clamp(x, width))
      }
      // Offscreen motion on the same side changes neither the playhead nor
      // bar colours. Crossing the entire viewport must still repaint it.
      if (last.cursor !== cursor && !(last.cursor < 0 && cursor < 0)
          && !(last.cursor > width && cursor > width)) {
        include(last.cursor)
        include(cursor)
      }
      if (last.hover !== hover) {
        for (const value of [last.hover, hover]) {
          if (value === null) continue
          const x = xAt(value)
          if (x + 1 >= -1 / ratio && x <= width + 1 / ratio) include(x)
        }
      }
      if (max < min) return
      // Clip at integer device pixel edges to avoid dark seams at fractional zoom.
      start = Math.max(0, Math.floor((min - 3) * ratio))
      stop = Math.min(pixels, Math.ceil((max + 3) * ratio))
    }
    last = {width, height, ratio, left, cursor, hover, amplitudes}
    // A wide seek is cheaper to repaint in place than to composite a large strip.
    if (stop - start > pixels / 5) {
      start = 0
      stop = pixels
    }
    const partial = start > 0 || stop < pixels
    // Some Canvas backends round translucent edges differently under clip().
    // Paint the same coordinates as a full frame on a reusable scratch surface.
    // Copy only the changed device columns, without scaling or blending old pixels.
    if (partial && rows > 0 && stop > start && typeof document !== 'undefined'
        && typeof surface.drawImage === 'function') {
      scratch ??= document.createElement('canvas').getContext('2d', {
        alpha: attributes?.alpha ?? true,
        colorSpace: attributes?.colorSpace ?? 'srgb',
        willReadFrequently: readback,
      })
      if (scratch) {
        if (scratch.canvas.width !== pixels) scratch.canvas.width = pixels
        if (scratch.canvas.height !== rows) scratch.canvas.height = rows
        ctx = scratch
      }
    }
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    if (partial && ctx === surface) {
      ctx.save()
      ctx.beginPath()
      ctx.rect(start, 0, stop - start, rows)
      ctx.clip()
    }
    ctx.clearRect(start, 0, stop - start, rows)
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    const first = Math.max(0, Math.floor(start / ratio / 2) * 2 - 2)
    const end = Math.min(width, stop / ratio + 2)
    let played = cursor > first
    ctx.fillStyle = played ? ink : '#a6b9cd'
    for (let x = first; x < end; x += 2) {
      const size = Math.max(1, (height - 4) * amplitudes[x / 2] / 255)
      if (played && x >= cursor) {
        played = false
        ctx.fillStyle = '#a6b9cd'
      }
      ctx.fillRect(x, (height - size) / 2, 1.55, size)
    }
    // Keep the original overlay order. Clipping also covers translucent paint.
    // Canvas still processes off-clip draws. Cull each overlay independently.
    // A liked chapter can cross the strip even when its marker is far outside.
    const low = start / ratio - 1, high = stop / ratio + 1
    let from = 0, until = chapters.length
    if (ordered) {
      while (from < until) {
        const mid = Math.floor((from + until) / 2)
        if (xAt(chapters[mid].end_time) + 1 <= low) from = mid + 1
        else until = mid
      }
    }
    for (let index = from; index < chapters.length; index++) {
      const chapter = chapters[index]
      const x = xAt(chapter.start_time)
      if (ordered && x >= high) break
      if (chapter.liked) {
        const endX = xAt(chapter.end_time)
        if (Math.min(x, endX) < high && Math.max(x, endX) > low) {
          ctx.fillStyle = '#ff0000'
          ctx.fillRect(x, height - 2, endX - x, 2)
        }
      }
      if (x > 0 && x < width && x + 1 > low && x < high) {
        ctx.fillStyle = '#ffffff94'
        ctx.fillRect(x, 0, 1, height)
      }
    }
    if (bounds) {
      ctx.fillStyle = '#070f1ec7'
      ctx.fillRect(0, 0, clamp(xAt(bounds[0]), width), height)
      ctx.fillRect(clamp(xAt(bounds[1]), width), 0, width, height)
    }
    if (cursor >= 0 && cursor <= width) {
      ctx.fillStyle = '#fff'
      ctx.fillRect(clamp(cursor - 1, width - 2), 0, 2, height)
    }
    if (hover !== null) {
      ctx.fillStyle = '#ffffffb5'
      ctx.fillRect(xAt(hover), 0, 1, height)
    }
    if (ctx !== surface) {
      surface.setTransform(1, 0, 0, 1, 0, 0)
      try {
        if (readback) {
          // Replace the strip as device pixels. No filtering, compositing,
          // stale alpha or promotion from CPU to GPU via drawImage.
          const strip = ctx.getImageData(start, 0, stop - start, rows)
          surface.putImageData(strip, start, 0)
        } else {
          surface.clearRect(start, 0, stop - start, rows)
          surface.drawImage(ctx.canvas, start, 0, stop - start, rows, start, 0, stop - start, rows)
        }
      } catch {
        // A blocked pixel transfer must not leave a cleared or stale frame.
        fullOnly = true
        scratch = null
        last = undefined
        paint(amplitudes, width, height, ratio, left, play, hover)
      }
    } else if (partial) ctx.restore()
  }
}
