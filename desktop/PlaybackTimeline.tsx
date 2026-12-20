import { useId, useLayoutEffect, useRef } from 'react'
import { timelineChapters, validateSeekIntent } from './playbackSeek'
import { SeekTimeline } from './SeekTimeline'
import { hotspotAreaPoints, hotspotEnvelopePath } from './playbackHotspots'
import type { PlaybackHotspots, PlaybackStatus } from './shared'
import type { VideoBufferCoverage } from './videoBuffering'

// The desktop backend publishes a fresh snapshot about once a second.
const MAX_PREDICTION_SECONDS = 1.35
const CORRECTION_SECONDS = 0.6

type Props = {
  status: PlaybackStatus
  displayTitle?: string
  seekEnabled?: boolean
  seekPending?: boolean
  snapChapters?: boolean
  onSeek?: (seconds: number, mediaId: string) => void
  overlayContainer?: HTMLElement | null
  hotspots?: PlaybackHotspots | null
  expandedHitTarget?: boolean
  videoBuffered?: VideoBufferCoverage | null
}

function finiteNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function safePreferredRegion(
  status: PlaybackStatus,
  duration: number | null,
): { startPercent: number; endPercent: number } | null {
  if (!status.finite || status.live || !status.region.active || duration === null || duration <= 0) return null
  const projectedStart = status.region.start_seconds === null ? 0 : finiteNumber(status.region.start_seconds)
  const projectedEnd = status.region.end_seconds === null ? duration : finiteNumber(status.region.end_seconds)
  if (projectedStart === null || projectedEnd === null) return null
  const start = Math.min(duration, Math.max(0, projectedStart))
  const end = Math.min(duration, Math.max(0, projectedEnd))
  if (end <= start) return null
  return {
    startPercent: (start / duration) * 100,
    endPercent: (end / duration) * 100,
  }
}


export function PlaybackTimeline({
  status, displayTitle = status.title || 'Media', seekEnabled = false, seekPending = false,
  snapChapters = false, onSeek, overlayContainer, hotspots = null, expandedHitTarget = false, videoBuffered,
}: Props) {
  const duration = finiteNumber(status.duration_seconds)
  const percent = finiteNumber(status.percent)
  const progress = status.finite && !status.live && duration !== null && duration > 0 && percent !== null
    ? Math.min(100, Math.max(0, percent)) : null
  const chapterMarkers = progress === null ? [] : timelineChapters(status)
  const currentChapterMarker = chapterMarkers.find((marker) => marker.current)
  const preferredRegion = progress === null ? null : safePreferredRegion(status, duration)
  const bufferedSeconds = finiteNumber(status.buffered_seconds)
  const bufferedEndPercent = progress !== null && duration !== null && duration > 0 && bufferedSeconds !== null
    ? Math.min(100, Math.max(progress, ((status.position_seconds + Math.max(0, bufferedSeconds)) / duration) * 100))
    : null
  const areaId = useId().replace(/:/g, '') + '-seek-area'
  const activeHotspots = hotspots?.media_id === status.media_id ? hotspots : null
  const hotspotPoints = duration !== null && activeHotspots ? hotspotAreaPoints(activeHotspots, duration) : ''
  const hotspotEnvelope = duration !== null && activeHotspots ? hotspotEnvelopePath(activeHotspots, duration) : ''
  const videoRanges = progress !== null && duration !== null && videoBuffered?.mediaId === status.media_id
    ? videoBuffered.ranges.filter(({ start, end }) => Number.isFinite(start) && Number.isFinite(end)
      && start >= 0 && end > start && end <= duration).slice(0, 64) : []
  const seekInteractive = Boolean(progress !== null && onSeek
    && validateSeekIntent(status, status.media_id, status.position_seconds, seekEnabled).ok)
  // A confirmed in-flight seek temporarily publishes Seeking. Retain only its
  // existing draft panel; the controls remain disabled until authoritative readiness.
  const retainPendingPreview = seekPending && ['seeking','playing','paused'].includes(status.state)
    && validateSeekIntent({ ...status, state: 'paused' }, status.media_id, status.position_seconds, true).ok
  const timelineIdentity = JSON.stringify([status.media_id, duration, status.region, seekInteractive || retainPendingPreview,
    chapterMarkers.map((marker) => [marker.title, marker.start_time, marker.end_time])])
  const fillRef = useRef<HTMLProgressElement>(null)
  const playheadRef = useRef<HTMLSpanElement>(null)
  const audioBufferRef = useRef<HTMLSpanElement>(null)
  const lastFrame = useRef<{ element: HTMLProgressElement; key: string; seconds: number; sampled: number } | null>(null)
  const position = status.position_seconds
  const end = status.region.active ? status.region.end_seconds ?? duration : duration
  const rate = status.playback_rate ?? 1
  const advancing = (status.state === 'playing' || status.state === 'crossfading')
    && !status.policy.blocked && !seekPending
  useLayoutEffect(() => {
    const fill = fillRef.current
    const playhead = playheadRef.current
    if (!fill || !playhead || duration === null || end === null || progress === null) {
      lastFrame.current = null
      return
    }
    const limit = Math.min(duration, Math.max(position, end))
    const paint = (seconds: number) => {
      const percent = Math.min(100, Math.max(0, (seconds / duration) * 100))
      fill.value = percent
      const offset = `${percent}%`
      playhead.style.left = offset
      if (audioBufferRef.current) audioBufferRef.current.style.left = offset
    }
    if (!advancing || position >= limit) {
      lastFrame.current = null
      paint(position)
      return
    }

    // Reconcile small differences between the renderer clock and the player.
    // Seeks and new tracks start directly at the authoritative position.
    const previous = lastFrame.current
    const difference = (previous?.seconds ?? position) - position
    const correction = previous?.element === fill && previous.key === timelineIdentity
      && position >= previous.sampled && Math.abs(difference) < 0.3 * rate ? difference : 0
    let started: number | undefined
    let frame: number
    const tick = (now: number) => {
      started ??= now
      const elapsed = Math.min(MAX_PREDICTION_SECONDS, Math.max(0, (now - started) / 1000))
      const seconds = Math.min(limit, position + elapsed * rate
        + correction * Math.max(0, 1 - elapsed / CORRECTION_SECONDS))
      paint(seconds)
      lastFrame.current = { element: fill, key: timelineIdentity, seconds, sampled: position }
      if (elapsed < MAX_PREDICTION_SECONDS && seconds < limit) frame = requestAnimationFrame(tick)
    }
    paint(Math.min(limit, position + correction))
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [advancing, duration, end, position, progress, rate, timelineIdentity])

  const progressContents = (
    <>
      {hotspotPoints && (
        <svg className="playback-hotspots" viewBox="0 0 1000 30" preserveAspectRatio="none"
          role="img" aria-label="Personal interaction hotspots">
          <title>Personal interaction hotspots based on your deliberate seek destinations</title>
          <defs>
            <linearGradient id={areaId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--accent)" stopOpacity=".93" />
              <stop offset="100%" stopColor="var(--accent)" stopOpacity=".19" />
            </linearGradient>
          </defs>
          <path d={hotspotEnvelope} fill={`url(#${areaId})`} stroke="var(--accent)" strokeOpacity=".96"
            strokeWidth="1.25" vectorEffect="non-scaling-stroke" />
          <polygon points={hotspotPoints} fill="white" fillOpacity=".78" />
        </svg>
      )}
      <progress
        ref={fillRef}
        className="playback-progress"
        aria-label={`Playback progress for ${displayTitle}`}
        aria-valuetext={`${Math.round(progress ?? 0)}%`}
        max="100"
        value={progress ?? 0}
      />
      {bufferedEndPercent !== null && bufferedEndPercent > (progress ?? 0) && (
        <span ref={audioBufferRef} className={`playback-buffered-region${videoBuffered !== undefined ? ' has-video-buffer' : ''}`}
          data-buffer-kind="audio" aria-hidden="true" style={{
          left: `${progress ?? 0}%`,
          right: `${100 - bufferedEndPercent}%`,
        }} />
      )}
      {videoRanges.map(({ start, end }) => <span key={`${start}-${end}`}
        className="playback-video-buffered-region" data-buffer-kind="video" aria-hidden="true"
        data-start-seconds={start} data-end-seconds={end}
        style={{ left: `${start / duration! * 100}%`, width: `${(end - start) / duration! * 100}%` }} />)}
      <span ref={playheadRef} className="playback-position-dot" aria-hidden="true" style={{ left: `${progress ?? 0}%` }} />
      {preferredRegion && (
        <span
          className="playback-preferred-region"
          data-start-percent={preferredRegion.startPercent}
          data-end-percent={preferredRegion.endPercent}
          aria-hidden="true"
          style={{
            left: `${preferredRegion.startPercent}%`,
            width: `${preferredRegion.endPercent - preferredRegion.startPercent}%`,
          }}
        />
      )}
      {chapterMarkers.length > 0 && (
        <span className="playback-chapter-markers" aria-hidden="true">
          {currentChapterMarker && (
            <span
              className="playback-chapter-current"
              data-chapter-index={currentChapterMarker.index}
              style={{
                left: `${currentChapterMarker.start_percent}%`,
                width: `${currentChapterMarker.end_percent - currentChapterMarker.start_percent}%`,
              }}
            />
          )}
          {chapterMarkers.filter(marker => marker.liked).map(marker => (
            <span key={'liked-' + marker.index} className="liked-segment"
              style={{ left: marker.start_percent + '%', width: (marker.end_percent - marker.start_percent) + '%' }} />
          ))}
          {chapterMarkers.filter((marker) => marker.start_percent > 0).map((marker) => (
            <span
              key={`${marker.index}-${marker.start_percent}`}
              className="playback-chapter-boundary"
              data-chapter-index={marker.index}
              style={{ left: `${marker.start_percent}%` }}
            />
          ))}
        </span>
      )}
    </>
  )

  return <>{progress !== null ? (
    onSeek ? (
      <SeekTimeline
        key={timelineIdentity}
        status={status}
        enabled={seekInteractive}
        pending={seekPending}
        snapChapters={snapChapters}
        onSeek={onSeek}
        overlayContainer={overlayContainer}
        expandedHitTarget={expandedHitTarget}
      >
        {progressContents}
      </SeekTimeline>
    ) : (
      <span className={`playback-progress-track ${expandedHitTarget ? 'has-expanded-hit-target' : ''}`}>{progressContents}</span>
    )
  ) : (
    <span className={`playback-progress-placeholder ${status.live ? 'is-live' : 'is-unknown'}`} aria-hidden="true" />
  )}</>
}
