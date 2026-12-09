import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** Renders markdown (no raw HTML, so untrusted text can't inject markup). */
export default function Md({ children }: { children: string }) {
  return <div className="md-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown></div>
}
