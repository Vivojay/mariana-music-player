import type { PlaybackHotspotBin, PlaybackHotspots } from './shared.js'

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function count(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

/** Allowlist the local aggregate before it reaches either renderer surface. */
export function projectPlaybackHotspots(value: unknown): PlaybackHotspots | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Record<string, unknown>
  if (raw.schema_version !== 1 || typeof raw.media_id !== 'string' || !raw.media_id
    || /(?:https?:\/\/|[a-z]:[\\/]|\\\\|\b(?:cookie|token|secret|authorization)\b)/i.test(raw.media_id)
    || (raw.label !== 'Personal interaction hotspots' && raw.label !== 'Deliberate seek hotspots') || raw.scaling !== 'log1p'
    || !finite(raw.bin_seconds) || raw.bin_seconds <= 0 || !Array.isArray(raw.bins)
    || raw.bins.length > 256) return null

  const bins: PlaybackHotspotBin[] = []
  let previousEnd = 0
  for (const item of raw.bins) {
    if (!item || typeof item !== 'object') return null
    const bin = item as Record<string, unknown>
    if (!finite(bin.start_seconds) || !finite(bin.end_seconds)
      || bin.start_seconds < previousEnd || bin.end_seconds <= bin.start_seconds
      || !count(bin.play_starts) || !count(bin.play_resumes) || !count(bin.pauses)
      || !count(bin.seek_destinations) || !count(bin.total)
      || bin.total !== bin.play_starts + bin.play_resumes + bin.pauses + bin.seek_destinations
      || !finite(bin.intensity) || bin.intensity < 0 || bin.intensity > 1
      || bin.scaling !== 'log1p') return null
    bins.push({
      start_seconds: bin.start_seconds,
      end_seconds: bin.end_seconds,
      play_starts: bin.play_starts,
      play_resumes: bin.play_resumes,
      pauses: bin.pauses,
      seek_destinations: bin.seek_destinations,
      total: bin.total,
      intensity: bin.intensity,
      scaling: 'log1p',
    })
    previousEnd = bin.end_seconds
  }
  const activity = raw.activity as Record<string, unknown> | undefined | null
  return {
    schema_version: 1,
    media_id: raw.media_id,
    label: 'Personal interaction hotspots',
    scaling: 'log1p',
    bin_seconds: raw.bin_seconds,
    bins,
    ...(activity && count(activity.starts) && count(activity.finishes)
      ? { activity: { starts: activity.starts, finishes: activity.finishes } } : {}),
  }
}

function visibleHotspotSteps(hotspots: PlaybackHotspots, duration: number) {
  if (!Number.isFinite(duration) || duration <= 0) return []
  return hotspots.bins.flatMap(bin => {
    const start = Math.max(0, bin.start_seconds / duration * 1000)
    const end = Math.min(1000, bin.end_seconds / duration * 1000)
    const height = Math.min(28, Math.max(0, bin.intensity * 28))
    return end > start && height > 0 ? [{ start, end, y: 30 - height }] : []
  })
}

export function hotspotAreaPoints(hotspots: PlaybackHotspots, duration: number): string {
  const steps = visibleHotspotSteps(hotspots, duration)
  if (steps.length === 0) return ''
  const points = ['0,30']
  for (const { start, end, y } of steps) {
    points.push(`${start},30`, `${start},${y}`, `${end},${y}`, `${end},30`)
  }
  points.push('1000,30')
  return points.join(' ')
}

export function hotspotEnvelopePath(hotspots: PlaybackHotspots, duration: number): string {
  const steps = visibleHotspotSteps(hotspots, duration)
  if (steps.length === 0) return ''

  const edges: { x: number; y: number }[] = []
  for (const [index, step] of steps.entries()) {
    if (step.y !== steps[index - 1]?.y || steps[index - 1]?.end !== step.start) {
      edges.push({ x: step.start, y: step.y })
    }
    if (steps[index + 1]?.start !== step.end) edges.push({ x: step.end, y: 30 })
  }

  // Keep plateaus and empty stretches. Round only a narrow band around each change.
  const radius = hotspots.bin_seconds / duration * 1000 * .18
  let path = 'M0,30'
  let y = 30
  for (const [index, edge] of edges.entries()) {
    const left = edge.x - Math.min(radius, (edge.x - (edges[index - 1]?.x ?? 0)) / 2)
    const right = edge.x + Math.min(radius, ((edges[index + 1]?.x ?? 1000) - edge.x) / 2)
    path += ` L${left},${y} C${edge.x},${y} ${edge.x},${edge.y} ${right},${edge.y}`
    y = edge.y
  }
  return `${path} L1000,30 Z`
}
