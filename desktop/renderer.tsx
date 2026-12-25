import React, { Suspense } from 'react'
import ReactDOM from 'react-dom/client'
import '@fontsource-variable/cascadia-code/index.css'
import { Surface } from './RendererSurface'
import './styles.css'
import './playerStage.css'
import { readSelection, resolveTheme, themeStyle } from './themes'

const surface = new URLSearchParams(window.location.search).get('surface')
if (surface === 'mini' || surface === 'video') {
  const applyPalette = () => {
    try { document.documentElement.dataset.occasion = localStorage.getItem('mariana.occasion') || '' } catch { /* Optional. */ }
    for (const [key, value] of Object.entries(themeStyle(resolveTheme(readSelection())))) {
      document.documentElement.style.setProperty(key, String(value))
    }
  }
  applyPalette()
  window.addEventListener('storage', applyPalette)
}
document.title = surface === 'mini' ? 'Mariana Mini-player' : surface === 'video' ? 'Mariana Video' : 'Mariana'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><Suspense fallback={null}><Surface /></Suspense></React.StrictMode>,
)
