"use client";

import { memo, useRef, useState } from "react";
import { Check, ChevronDown, Copy, FileText, Sparkles } from "lucide-react";

export type Section = { location: string; content: string };
type Source = Section & { name: string; number: number };
export type Reasoning = "factual" | "analytical" | "advisory";
export type Result = {
  question: string;
  answer: string;
  sources: Source[];
  reasoning?: Reasoning | "excerpts";
};

export function motion(): ScrollBehavior {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ? "instant"
    : "smooth";
}

export function Thinking({ question }: { question: string }) {
  return (
    <article className="pending">
      <h2>{question}</h2>
      <div role="status" className="thinking">
        <Sparkles size={18} />
        Reviewing sources
        <span aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
      </div>
    </article>
  );
}

function AnswerText({
  item,
  show,
}: {
  item: Result;
  show: (number: number) => void;
}) {
  const names = new Set(item.sources.map((s) => s.name));
  const labels = new Set(item.sources.map((s) => s.number));
  return (
    <p className="answer">
      {item.answer.split(/(\[\d{1,6}\])/g).map((part, i) => {
        const n = Number(part.slice(1, -1));
        if (i % 2 && labels.has(n)) {
          return (
            <button
              key={i}
              className="cite"
              aria-label={"Show source " + n}
              onClick={() => show(n)}
            >
              {part}
            </button>
          );
        }
        return (
          <span key={i}>
            {part.split(/(\n+)/).map((line, index) =>
              item.reasoning === "advisory" && line === "Suggestions" ? (
                <strong className="adviceTitle" key={index}>
                  Suggestions
                </strong>
              ) : names.has(line) ? (
                <strong className="documentName" key={index}>
                  {line}
                </strong>
              ) : (
                line
              ),
            )}
          </span>
        );
      })}
    </p>
  );
}

export const Response = memo(function Response({
  item,
  fresh,
}: {
  item: Result;
  fresh: boolean;
}) {
  const sources = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState("");
  function show(n: number) {
    const target = sources.current?.querySelector<HTMLDetailsElement>(
      'details[data-number="' + n + '"]',
    );
    if (!target) return;
    target.open = true;
    target.querySelector("summary")?.focus({ preventScroll: true });
    target.scrollIntoView({ behavior: motion(), block: "nearest" });
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(item.answer);
      setCopied("Copied");
    } catch {
      setCopied("Select the text to copy");
    }
    setTimeout(() => setCopied(""), 1700);
  }
  return (
    <article className={"message" + (fresh ? " fresh" : "")}>
      <h2>{item.question}</h2>
      <div className="byline">
        <span className="mark" />
        Quillnivo
        {item.reasoning && (
          <span className="answerMode">
            {item.reasoning === "excerpts" ? "Local excerpts" : item.reasoning}
          </span>
        )}
        <button
          className="icon copy"
          title="Copy answer"
          aria-label="Copy answer"
          onClick={copy}
        >
          <span role="status">{copied}</span>
          {copied === "Copied" ? <Check size={16} /> : <Copy size={16} />}
        </button>
      </div>
      <AnswerText item={item} show={show} />
      {item.sources.length > 0 && (
        <div ref={sources} className="sources">
          <div className="sourceTitle">
            Sources <span>{item.sources.length}</span>
          </div>
          {item.sources.map((s) => (
            <details key={s.number} data-number={s.number}>
              <summary>
                <span className="number">{s.number}</span>
                <FileText size={15} />
                <strong>{s.name}</strong>
                <span className="location">{s.location}</span>
                <ChevronDown size={16} />
              </summary>
              <p>{s.content}</p>
            </details>
          ))}
        </div>
      )}
    </article>
  );
});
