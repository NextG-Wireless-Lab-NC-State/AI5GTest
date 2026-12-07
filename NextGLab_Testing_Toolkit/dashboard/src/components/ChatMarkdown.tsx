import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

export function ChatMarkdown({ content }: { content: string }) {
  return (
    <div className="prose prose-invert prose-sm max-w-none prose-pre:bg-console-bg prose-pre:border prose-pre:border-console-border prose-code:text-sky-300">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{content || ''}</ReactMarkdown>
    </div>
  )
}
