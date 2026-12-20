import type { PlaybackChapterMarker } from './shared.js'

const clamp = (n: number, max: number) => Math.min(max, Math.max(0, n))

// One painter per layout effect. Replacing the song, zoom, chapters, region or
// theme starts with an empty history. A moving viewport also needs every bar.
export function wavePainter(
  ctx: CanvasRenderingContext2D, span: number, ink: string,
  chapters: readonly PlaybackChapterMarker[], bounds: [number, number] | null,
) {
  let last: {
    width: number, height: number, ratio: number, left: number,
    cursor: number, hover: number | null, amplitudes: readonly number[]
  } | undefined

  return (amplitudes: readonly number[], width: number, height: number, ratio: number,
          left: number, play: number, hover: number | null) => {
    const xAt = (time: number) => (time - left) / span * width
    const cursor = xAt(play)
    const pixels = Math.round(width * ratio), rows = Math.round(height * ratio)
    const resized = ctx.canvas.width !== pixels || ctx.canvas.height !== rows
    if (resized) {
      ctx.canvas.width = pixels
      ctx.canvas.height = rows
    }

    let start = 0, stop = pixels
    if (!resized && last && last.width === width && last.height === height && last.ratio === ratio
        && last.left === left && last.amplitudes === amplitudes
        && Number.isFinite(last.cursor) && Number.isFinite(cursor)) {
      // Include both previous and current indicator positions plus any bars
      // whose played/unplayed color changed, in either direction.
      let min = width, max = 0
      const include = (x: number) => {
        min = Math.min(min, clamp(x, width))
        max = Math.max(max, clamp(x, width))
      }
      if (last.cursor !== cursor) {
        include(last.cursor)
        include(cursor)
      }
      if (last.hover !== hover) {
        if (last.hover !== null) include(xAt(last.hover))
        if (hover !== null) include(xAt(hover))
      }
      if (max < min) return
      // Clip at integer device pixel edges to avoid dark seams at fractional zoom.
      start = Math.max(0, Math.floor((min - 3) * ratio))
      stop = Math.min(pixels, Math.ceil((max + 3) * ratio))
    }
    last = {width, height, ratio, left, cursor, hover, amplitudes}
    const partial = start > 0 || stop < pixels
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    if (partial) {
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
    for (const chapter of chapters) {
      const x = xAt(chapter.start_time)
      if (chapter.liked) {
        ctx.fillStyle = '#ff0000'
        ctx.fillRect(x, height - 2, xAt(chapter.end_time) - x, 2)
      }
      if (x > 0 && x < width) {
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
    if (partial) ctx.restore()
  }
}
