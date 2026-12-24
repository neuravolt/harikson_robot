import { useEffect, useState } from 'react'

// Theme choice (Auto follows the phone or computer), shared by the customer app and the admin panel
export function useTheme(className = '') {
  const [theme, setTheme] = useState(() => localStorage.getItem('theme') || 'auto')
  useEffect(() => {
    localStorage.setItem('theme', theme)
    const mq = matchMedia('(prefers-color-scheme: light)')
    const apply = () => {
      const t = theme === 'auto' ? (mq.matches ? 'light' : 'dark') : theme
      document.documentElement.dataset.theme = t
      document.querySelector('meta[name=theme-color]')?.setAttribute('content', className ? '#5a2fc2' : t === 'light' ? '#f3f5fa' : '#050814')
    }
    apply(); mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [theme])
  return (
    <select className={className} aria-label="Theme" style={{ marginBottom: 8 }} value={theme} onChange={e => setTheme(e.target.value)}>
      <option value="auto">Theme: Auto</option>
      <option value="light">Theme: Light</option>
      <option value="dark">Theme: Dark</option>
    </select>
  )
}
