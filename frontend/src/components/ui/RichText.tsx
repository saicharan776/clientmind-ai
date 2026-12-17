import React from "react";

/**
 * Safely renders lightweight inline markdown (**bold** and `code`) into React elements
 * without using dangerouslySetInnerHTML.
 */
export function RichText({ text, className = "" }: { text: string; className?: string }) {
  const lines = text.split("\n");

  return (
    <div className={`space-y-1.5 ${className}`}>
      {lines.map((line, lineIdx) => {
        if (!line.trim()) {
          return <div key={lineIdx} className="h-1" />;
        }
        const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
        return (
          <p key={lineIdx} className="leading-relaxed">
            {parts.map((part, idx) => {
              if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
                return (
                  <strong key={idx} className="font-semibold text-slate-900">
                    {part.slice(2, -2)}
                  </strong>
                );
              }
              if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
                return (
                  <code
                    key={idx}
                    className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[11px] text-slate-800"
                  >
                    {part.slice(1, -1)}
                  </code>
                );
              }
              return <React.Fragment key={idx}>{part}</React.Fragment>;
            })}
          </p>
        );
      })}
    </div>
  );
}
