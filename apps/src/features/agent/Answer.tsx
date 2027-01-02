import type { ReactNode } from "react";
import css from "./Conversation.module.css";

// Parse only text, emphasis, inline code and simple pipe tables. Model content
// never creates an executable link, raw HTML, or a workspace action.
function inline(text: string) {
  return text
    .split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g)
    .map((part, i) =>
      part.startsWith("**") && part.endsWith("**") ? (
        <strong key={i}>{part.slice(2, -2)}</strong>
      ) : part.startsWith("`") && part.endsWith("`") ? (
        <code key={i}>{part.slice(1, -1)}</code>
      ) : (
        part
      ),
    );
}
const cells = (s: string) =>
  s
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((x) => x.trim());
export function Answer({ text }: { text: string }) {
  const rows = text.split("\n"),
    nodes: ReactNode[] = [];
  for (let i = 0; i < rows.length; i++) {
    const fields = cells(rows[i]);
    const divider = cells(rows[i + 1] ?? "");
    if (
      fields.length > 1 &&
      fields.length === divider.length &&
      divider.every((x) => /^:?-{2,}:?$/.test(x))
    ) {
      const start = i;
      i += 2;
      const values: string[][] = [];
      while (i < rows.length && cells(rows[i]).length === fields.length)
        values.push(cells(rows[i++]));
      i--;
      nodes.push(
        <div className={css.answerTable} key={start}>
          <table>
            <thead>
              <tr>
                {fields.map((x, n) => (
                  <th key={n}>{inline(x)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {values.map((row, j) => (
                <tr key={j}>
                  {row.map((s, n) => (
                    <td key={n}>{inline(s)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    } else if (/^#{1,4}\s+/.test(rows[i]))
      nodes.push(
        <strong key={i}>
          {inline(rows[i].replace(/^#+\s+/, ""))}
          {"\n"}
        </strong>,
      );
    else if (/^---+$/.test(rows[i].trim())) nodes.push(<hr key={i} />);
    else
      nodes.push(
        <span key={i}>
          {inline(rows[i])}
          {i + 1 < rows.length ? "\n" : ""}
        </span>,
      );
  }
  return <div className={css.answer}>{nodes}</div>;
}
