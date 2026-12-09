import type { ReactNode } from 'react'

const S = ({ children }: { children: ReactNode }) => (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
)
export const FocusIcon = () => <S><circle cx="12" cy="12" r="3.2" /><path d="M12 3v3M12 18v3M3 12h3M18 12h3" /></S>
export const TidyIcon = () => <S><rect x="3.5" y="4" width="6.5" height="6.5" rx="1.4" /><rect x="14" y="4" width="6.5" height="6.5" rx="1.4" /><rect x="3.5" y="13.5" width="6.5" height="6.5" rx="1.4" /><rect x="14" y="13.5" width="6.5" height="6.5" rx="1.4" /></S>
export const AddIcon = () => <S><rect x="3.5" y="3.5" width="17" height="17" rx="3" /><path d="M12 8v8M8 12h8" /></S>
export const UndoIcon = () => <S><path d="M9 14 4 9l5-5" /><path d="M4 9h10a6 6 0 0 1 0 12h-3" /></S>
export const RedoIcon = () => <S><path d="m15 14 5-5-5-5" /><path d="M20 9H10a6 6 0 0 0 0 12h3" /></S>

const N = ({ children }: { children: ReactNode }) => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
)
/** A small icon per node type so the kind of node reads at a glance. */
export function NodeIcon({ type }: { type: string }) {
  switch (type) {
    case 'AIWriter': return <N><path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z" /><path d="M18.5 15v4M16.5 17h4" /></N>
    case 'ScriptNote': return <N><path d="M6 3h9l4 4v14H6z" /><path d="M14 3v5h5M9 13h7M9 17h5" /></N>
    case 'LoadImage': return <N><rect x="3.5" y="4.5" width="17" height="15" rx="2.2" /><circle cx="9" cy="10" r="1.7" /><path d="M4 17l5-4.5 4 3.5 3-2.5 4 3.5" /></N>
    case 'Wan22ImageToVideo': return <N><rect x="3" y="5" width="18" height="14" rx="2.4" /><path d="M10 9.2v5.6l4.8-2.8z" /></N>
    case 'StitchFilm': return <N><path d="M4 7h6a3 3 0 0 1 3 3v4a3 3 0 0 0 3 3h4" /><path d="M4 17h6M17 14l3 3-3 3" /></N>
    case 'LoadAudio': return <N><path d="M9 18V6l10-2v12" /><circle cx="6.5" cy="18" r="2.5" /><circle cx="16.5" cy="16" r="2.5" /></N>
    case 'SaveVideo': return <N><path d="M12 4v11M7.5 10.5 12 15l4.5-4.5" /><path d="M4 19h16" /></N>
    case 'MarkdownNote': return <N><path d="M5 4h14v12l-4 4H5z" /><path d="M15 20v-4h4" /></N>
    default: return <N><rect x="4" y="4" width="16" height="16" rx="3" /></N>
  }
}
export const TYPE_LABEL: Record<string, string> = { AIWriter: 'AI Writer', ScriptNote: 'Script', LoadImage: 'Picture', Wan22ImageToVideo: 'Video shot', StitchFilm: 'Stitch', LoadAudio: 'Music', SaveVideo: 'Save', MarkdownNote: 'Note' }
