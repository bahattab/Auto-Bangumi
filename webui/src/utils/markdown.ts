/**
 * Safe Markdown subset for plugin READMEs: escape all HTML first, then recognize headings, paragraphs,
 * lists, code blocks, inline code, bold/italic and links. Links accept http(s) only, images keep only
 * alt text, raw HTML always shows as text. The output is safe for v-html.
 */

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function emphasis(html: string): string {
  return html
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|\W)__(.+?)__(?=\W|$)/g, '$1<strong>$2</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/(^|\W)_(.+?)_(?=\W|$)/g, '$1<em>$2</em>');
}

// Swap inline code and links for placeholders first so emphasis syntax cannot alter them (e.g. _ in URLs)
function inline(raw: string): string {
  const tokens: string[] = [];
  const hold = (html: string) => `\uE000${tokens.push(html) - 1}\uE000`;
  let html = escapeHtml(raw)
    .replace(/`([^`]+)`/g, (_, code: string) => hold(`<code>${code}</code>`))
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, text: string, url: string) =>
      /^https?:\/\//i.test(url)
        ? hold(
            `<a href="${url}" target="_blank" rel="noopener noreferrer">${emphasis(
              text
            )}</a>`
          )
        : text
    );
  html = emphasis(html);
  // Link text may contain inline code placeholders; restore layer by layer
  const held = /\uE000(\d+)\uE000/g;
  while (held.test(html))
    html = html.replace(held, (_, i: string) => tokens[+i]);
  return html;
}

const LIST_ITEM = /^\s*(?:([-*+])|(\d+)[.)])\s+(.*)$/;
const RULE = /^\s*([-*_])(?:\s*\1){2,}\s*$/;
const TABLE_ROW = /^\s*\|/;
const TABLE_SEP = /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$/;

// A GFM table row: strip leading/trailing pipes, then split on | (escaped \| not handled)
function tableCells(row: string, tag: 'th' | 'td'): string {
  const cells = row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|');
  return `<tr>${cells.map((c) => `<${tag}>${inline(c.trim())}</${tag}>`).join('')}</tr>`;
}

export function renderMarkdown(source: string): string {
  const lines = source
    .replace(/\uE000/g, '')
    .replace(/\r\n?/g, '\n')
    .split('\n');
  const out: string[] = [];
  let paragraph: string[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let code: string[] | null = null;

  const flush = () => {
    if (paragraph.length) out.push(`<p>${inline(paragraph.join(' '))}</p>`);
    paragraph = [];
    if (list) {
      const tag = list.ordered ? 'ol' : 'ul';
      const items = list.items.map((item) => `<li>${inline(item)}</li>`);
      out.push(`<${tag}>${items.join('')}</${tag}>`);
    }
    list = null;
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (code) {
      if (/^\s*```/.test(line)) {
        out.push(`<pre><code>${escapeHtml(code.join('\n'))}</code></pre>`);
        code = null;
      } else code.push(line);
      continue;
    }
    if (/^\s*```/.test(line)) {
      flush();
      code = [];
      continue;
    }
    // Table: a line starting with |, followed by a --- separator line
    if (TABLE_ROW.test(line) && TABLE_SEP.test(lines[i + 1] ?? '')) {
      flush();
      const rows: string[] = [];
      for (i += 2; i < lines.length && TABLE_ROW.test(lines[i]); i++)
        rows.push(tableCells(lines[i], 'td'));
      i--;
      out.push(
        `<table><thead>${tableCells(line, 'th')}</thead><tbody>${rows.join('')}</tbody></table>`
      );
      continue;
    }
    if (RULE.test(line)) {
      flush();
      out.push('<hr>');
      continue;
    }
    // A trailing # is a closing marker only when separated from the text by a space (e.g. "C#" is kept)
    const heading = /^\s*(#{1,6})\s+(.*?)(?:\s+#+)?\s*$/.exec(line);
    if (heading) {
      flush();
      // The README sits in the detail pane; headings start at h3 so they do not compete with the page title
      const level = Math.min(heading[1].length + 2, 6);
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      continue;
    }
    const item = LIST_ITEM.exec(line);
    // An ordered list may interrupt a paragraph only if it starts at 1, else a line like “2024. 起” would be read as a list
    if (
      item &&
      !(paragraph.length && item[2] !== undefined && item[2] !== '1')
    ) {
      const ordered = item[2] !== undefined;
      if (paragraph.length || (list && list.ordered !== ordered)) flush();
      list ??= { ordered, items: [] };
      list.items.push(item[3]);
      continue;
    }
    if (!line.trim()) {
      flush();
      continue;
    }
    // List item continuation lines merge into the previous item
    if (list && /^\s+/.test(line)) {
      list.items[list.items.length - 1] += ` ${line.trim()}`;
      continue;
    }
    if (list) flush();
    paragraph.push(line.trim());
  }
  // An unclosed code block is closed as a code block
  if (code) out.push(`<pre><code>${escapeHtml(code.join('\n'))}</code></pre>`);
  flush();
  return out.join('');
}
