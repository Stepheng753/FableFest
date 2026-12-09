export const THEMES = [
  { id: 'blue', label: 'Blue' },
  { id: 'dark', label: 'Dark' },
  { id: 'light', label: 'Light' },
  { id: 'grey', label: 'Grey' },
] as const

export const getTheme = (): string => {
  const t = localStorage.getItem('ff-theme') || 'blue'
  return THEMES.some((x) => x.id === t) ? t : 'blue'
}
export const applyTheme = (t: string) => { document.documentElement.dataset.theme = t; localStorage.setItem('ff-theme', t) }
applyTheme(getTheme())
