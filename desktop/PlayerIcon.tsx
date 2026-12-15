export type PlayerGlyph = 'play' | 'pause' | 'previous' | 'next' | 'heart' | 'block'

export function PlayerIcon({name, filled = false}: {name:PlayerGlyph; filled?:boolean}) {
  const paths = {
    play: 'M7 4.8a1 1 0 0 1 1.5-.86l12 7.2a1 1 0 0 1 0 1.72l-12 7.2A1 1 0 0 1 7 19.2Z',
    pause: 'M6 4h4.5v16H6zm7.5 0H18v16h-4.5z',
    previous: 'M4 5h2.5v14H4zm15.5 0v14L8 12z',
    next: 'M17.5 5H20v14h-2.5zM4.5 5 16 12 4.5 19z',
    heart: 'M20.8 4.9a5.5 5.5 0 0 0-7.8 0L12 6l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.3a5.5 5.5 0 0 0 0-7.8Z',
    block: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM5.65 5.65l12.7 12.7',
  }
  const outline = name === 'heart' || name === 'block'
  return <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" focusable="false">
    <path d={paths[name]} fill={outline && !filled ? 'none' : 'currentColor'}
      stroke={outline ? 'currentColor' : 'none'} strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" />
  </svg>
}
