"""Local extractive mode. Return original passages without model inference."""
import re
from collections import Counter

STOP = set("""a about all an and any are as at be been by can could compare contain contains
describe did do does document documents each explain file files find for from give has have he
her here his how i in include included includes information is it its list listed me mention mentioned
of on or please provide resume say show state stated tell that the their there these they
this to two was were what when where which who why will with would you your candidate explicitly""".split())


def terms(text):
    words = re.findall(r"[\w]+(?:\+\+|#)?", text.casefold())
    return {w.removesuffix("s") if len(w) > 4 else w for w in words if w not in STOP}


def _rank(doc, focus):
    lines = []
    seen = set()
    for loc, text in doc.sections:
        if not focus and loc.endswith(" · Links"):
            continue
        if focus:
            block = text.splitlines()
            for index, line in enumerate(block):
                if not line.isupper() or terms(line) != focus:
                    continue
                end = next((i for i in range(index+1, len(block)) if block[i].isupper()), len(block))
                section = "\n".join(block[index:end])
                if end > index + 1 and len(section) <= 4000:
                    return [(loc, section[i:i+350]) for i in range(0, len(section), 350)]
        for line in re.split(r"\n+|(?<=[.!?])\s+", text):
            line = line.strip()
            if not line or line in seen:
                continue
            seen.add(line)
            tokens = terms(line)
            if tokens:
                lines.append((loc, line, tokens))
    if focus:
        scored = [(len(tokens & focus), loc, line) for loc, line, tokens in lines]
        best = max((score for score, _, _ in scored), default=0)
        if best == 0:
            return []
        return [(loc, line) for score, loc, line in scored if score == best][:4]

    # Rank representative lines within each part of the document.
    frequencies = Counter(word for _, _, tokens in lines for word in tokens)
    count = min(5, len(lines))
    output = []
    for index in range(count):
        group = lines[index * len(lines)//count:(index + 1) * len(lines)//count]
        loc, line, _ = max(group, key=lambda r: sum(frequencies[t] for t in r[2]) / len(r[2])**0.5)
        output.append((loc, line))
    return output


def extract(documents, mode, question, fallback):
    focus = terms(question)
    if mode == "ask" and not focus:
        return {"answer": fallback, "sources": []}
    blocks, sources = [], []
    for doc in documents:
        excerpts = _rank(doc, focus)
        lines = []
        for loc, text in excerpts:
            number = len(sources) + 1
            sources.append(dict(number=number, name=doc.name, location=loc, content=text[:1400]))
            short = text[:350] + ("…" if len(text) > 350 else "")
            lines.append(f"• {short} [{number}]")
        if lines or mode == "compare":
            blocks.append(doc.name + "\n" + ("\n".join(lines) or fallback))
    if not sources:
        return {"answer": fallback, "sources": []}
    if mode == "compare":
        vocab = [terms(" ".join(text for _, text in doc.sections)) for doc in documents]
        shared = sorted(set.intersection(*vocab) - STOP)
        if shared:
            blocks.insert(0, "Shared terms · " + ", ".join(shared[:10]))
    return {"answer": "\n\n".join(blocks), "sources": sources}
