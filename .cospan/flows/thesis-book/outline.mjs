// Scan ATX headings only. Prose, examples, and metadata must not create writing jobs.
export function visibleLines(markdown) {
  const lines = markdown.replace(/^\uFEFF/u, '').split(/\r?\n/u);
  let front = lines[0]?.trimEnd() === '---';
  let fence, comment;
  const output = lines.map((line, i) => {
    if (front) {
      if (i && /^(?:---|\.\.\.)\s*$/u.test(line)) front = false;
      return '';
    }
    if (fence) {
      if (fence.test(line)) fence = null;
      return '';
    }
    const marker = !comment && /^ {0,3}(\x60{3,}|~{3,})/u.exec(line)?.[1];
    if (marker) {
      fence = new RegExp('^ {0,3}' + marker[0] + '{' + marker.length + ',}\\s*$');
      return '';
    }
    // Obsidian comments and HTML comments may span multiple headings.
    let visible = '';
    while (line) {
      if (comment) {
        const end = line.indexOf(comment);
        if (end < 0) break;
        line = line.slice(end + comment.length);
        comment = null;
      } else {
        const start = line.search(/<!--|%%/u);
        if (start < 0) return visible + line;
        visible += line.slice(0, start);
        const html = line.startsWith('<!--', start);
        comment = html ? '-->' : '%%';
        line = line.slice(start + (html ? 4 : 2));
      }
    }
    return visible;
  });
  if (front || fence || comment) throw new Error('Markdown 的属性、代码围栏或注释未闭合。');
  return output;
}

function chapterNumber(text) {
  if (/^\d+$/u.test(text)) return Number(text);
  const digit = value => '零一二三四五六七八九'.indexOf(value);
  if (!text.includes('十')) return digit(text);
  const [tens, ones] = text.split('十');
  return (tens ? digit(tens) : 1) * 10 + (ones ? digit(ones) : 0);
}

function headingId(title) {
  const plain = title.replaceAll('**', '').replaceAll('．', '.');
  const chapter = /^第\s*([1-9]\d*|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])\s*章/u.exec(plain);
  if (chapter) return String(chapterNumber(chapter[1]));
  return /^([1-9]\d*(?:\.[1-9]\d*)*)(?=$|[\s、:：\p{Script=Han}]|[.](?!\d))/u.exec(plain)?.[1];
}

// Use the same lexical rules for the source outline and every submitted draft.
function scanHeadings(markdown) {
  let inMath = false;
  const result = [];
  visibleLines(markdown).forEach((line, i) => {
    if (/^\s*\$\$\s*$/u.test(line)) inMath = !inMath;
    const match = !inMath && /^ {0,3}(#{1,6})\s+(.+?)\s*$/u.exec(line);
    if (!match) return;
    const level = match[1].length;
    const title = match[2].replace(/\s+#+$/u, '').trim();
    result.push({ line: i + 1, title, id: headingId(title) ?? null, level });
  });
  if (inMath) throw new Error('Markdown 公式块未闭合。');
  return result;
}

export function headingIssues(markdown, unit) {
  const issue = message => ({ unitIds: [unit.id], message });
  const expected = unit.headingMetadata;
  if (!expected?.length) return [issue('未提供原始标题层级，请重新提取提纲。')];
  let actual;
  try {
    actual = scanHeadings(markdown);
  } catch (error) {
    return [issue(error.message)];
  }
  const label = h => h ? '「' + '#'.repeat(h.level) + ' ' + h.title + '」' : '无标题';
  const issues = [];
  for (let i = 0; i < Math.max(expected.length, actual.length); i++) {
    const a = actual[i], e = expected[i];
    if (!e || !a || e.id !== a.id || e.title !== a.title || e.level !== a.level) {
      issues.push(issue('第 ' + (i + 1) + ' 个标题应为' + label(e) + '，稿件中为' + label(a) + '。'));
    }
  }
  return issues;
}

export function parseOutline(markdown) {
  const chapters = [];
  const stack = [];
  let chapter, current, section, outside = false;
  const fail = (line, what) => { throw new Error('提纲第 ' + line + ' 行' + what); };
  for (const { line, title, id, level } of scanHeadings(markdown)) {
    if (outside && level > chapter.level) continue;
    if (outside && id?.includes('.')) fail(line, '正文恢复时缺少章标题。');
    if (!id) {
      if (!chapter) continue;
      // Never attach bibliographies or appendix headings to the last numbered unit.
      if (level === chapter.level && /^(?:参考文献|致谢|附录(?:\s*[A-Za-z一二三四五六七八九十\d])?)(?:$|[\s：:])/u.test(title)) {
        outside = true;
        continue;
      }
      if (!current || level <= section.level) fail(line, '缺少明确的章或节编号，请检查「' + title + '」。');
    } else {
      outside = false;
      const parts = id.split('.');
      const depth = parts.length - 1;
      const parent = parts.slice(0, -1).join('.');
      if (depth && stack[depth - 1]?.id !== parent) fail(line, '缺少对应父标题 ' + parent + '，或编号顺序有误。');
      if (stack[depth] && Number(stack[depth].id.split('.').at(-1)) >= Number(parts.at(-1))) {
        fail(line, '编号重复或顺序有误 ' + id + '。');
      }
      stack.length = depth;
      stack.push({ id, level });
      if (!depth) {
        chapter = { id, title, level, units: [] };
        chapters.push(chapter);
        current = null;
        continue;
      }
      if (depth === 1) {
        section = { id, level };
        current = { id, title, headings: [], headingMetadata: [] };
        chapter.units.push(current);
      } else if (depth === 2 && (parent === '3.3' || parent === '3.4')) {
        // The first module carries the parent heading and introduction exactly once.
        if (current.id === parent) {
          current.id = id;
          current.title = title;
        } else {
          current = { id, title, headings: [], headingMetadata: [] };
          chapter.units.push(current);
        }
      }
    }
    current.headings.push(title);
    current.headingMetadata.push({ id, title, level });
  }
  if (!chapters.length) throw new Error('提纲中未找到带编号的 Markdown 章标题。');
  const empty = chapters.find(c => !c.units.length);
  if (empty) throw new Error('请在「' + empty.title + '」下列出带编号的小节。');
  return chapters;
}
