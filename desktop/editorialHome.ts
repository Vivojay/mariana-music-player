import type { HomepageItem, HomepageSection } from './shared'

export type EditorialLayout = 'editorial' | 'posters' | 'quiet'

export function initialEditorialLayout(): EditorialLayout {
  try {
    const saved = localStorage.getItem('mariana.home.editorial-layout')
    if (saved === 'posters' || saved === 'quiet') return saved
  } catch { /* Embedded/private runtimes can disable storage. */ }
  return 'editorial'
}

export function publisherName(source: string) {
  return source.split(' · ', 1)[0]
}

export function newestStory(items: HomepageItem[]) {
  return [...items].sort((a, b) => (b.published_at || '').localeCompare(a.published_at || ''))[0]
}

export function featuredStories(sections: HomepageSection[], limit = 3) {
  const found: HomepageItem[] = []
  const seen = new Set<string>()
  for (const section of ['following-news', 'culture', 'releases', 'publisher-editions']) {
    for (const item of sections.find(row => row.key === section)?.items || []) {
      const identity = item.link || item.id
      if (seen.has(identity)) continue
      seen.add(identity)
      found.push(item)
      if (found.length >= limit) return found
    }
  }
  return found
}

export function tickerStory(sections: HomepageSection[], current: string | null | undefined, status: string) {
  const tour = sections.find(section => section.key === 'on-tour')?.items[0]
  const follows = newestStory(sections.find(section => section.key === 'following-news')?.items || [])
  const headline = newestStory(sections.find(section => section.key === 'culture')?.items || [])
  if (tour) return { label: 'On tour', text: [tour.published_at, tour.title, tour.summary].filter(Boolean).join(' · '), link: tour.link }
  const story = follows || headline
  if (story) {
    return { label: follows ? 'Following' : 'Latest', text: story.title + ' · ' + publisherName(story.source), link: story.link }
  }
  return { label: current ? 'Now playing' : 'Home', text: current || status, link: null }
}
