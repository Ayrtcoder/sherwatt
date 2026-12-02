// React escapa todos los fragmentos. Los enlaces y el HTML se muestran como texto.
function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={index}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return <code key={index}>{part.slice(1, -1)}</code>
    }
    return part
  })
}

export function ChatText({ text }: { text: string }) {
  return (
    <div className="space-y-2 whitespace-pre-wrap [overflow-wrap:anywhere]">
      {text.trim().split(/\r?\n\s*\n/).map((block, index) => {
        const lines = block.split(/\r?\n/)
        if (lines.every((line) => /^\s*[-*+]\s+/.test(line))) {
          return <ul key={index} className="list-disc space-y-1 pl-4">{lines.map((line, row) => <li key={row}>{inline(line.replace(/^\s*[-*+]\s+/, ''))}</li>)}</ul>
        }
        if (lines.every((line) => /^\s*\d+\.\s+/.test(line))) {
          return <ol key={index} start={Number(lines[0].match(/\d+/)?.[0])} className="list-decimal space-y-1 pl-4">{lines.map((line, row) => <li key={row}>{inline(line.replace(/^\s*\d+\.\s+/, ''))}</li>)}</ol>
        }
        return <p key={index}>{inline(block.replace(/^#{1,6}\s+(.+)$/gm, '**$1**'))}</p>
      })}
    </div>
  )
}
