import { lazy } from 'react'

const surface = new URLSearchParams(window.location.search).get('surface')
export const Surface = surface === 'mini' ? lazy(() => import('./MiniPlayerApp'))
  : surface === 'video' ? lazy(() => import('./VideoWindowApp'))
  : lazy(() => import('./App'))
