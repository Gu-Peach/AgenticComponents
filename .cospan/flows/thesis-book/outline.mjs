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

export function parseOutline(markdown) {
  const chapters = [];
  const stack = [];
  let chapter, current, section, inMath = false;
  const fail = (i, what) => { throw new Error('提纲第 ' + (i + 1) + ' 行' + what); };
  visibleLines(markdown).forEach((line, i) => {
    if (/^\s*\$\$\s*$/u.test(line)) inMath = !inMath;
    const match = !inMath && /^ {0,3}(#{1,6})\s+(.+?)\s*$/u.exec(line);
    if (!match) return;
    const level = match[1].length;
    const title = match[2].replace(/\s+#+$/u, '').trim();
    const id = headingId(title);
    if (!id) {
      if (!chapter) return;
      if (!current || level <= section.level) fail(i, '缺少明确的章或节编号，请检查「' + title + '」。');
      current.headings.push(title);
      return;
    }
    const parts = id.split('.');
    const depth = parts.length - 1;
    const parent = parts.slice(0, -1).join('.');
    if (depth && stack[depth - 1]?.id !== parent) fail(i, '缺少对应父标题 ' + parent + '，或编号顺序有误。');
    if (stack[depth] && Number(stack[depth].id.split('.').at(-1)) >= Number(parts.at(-1))) {
      fail(i, '编号重复或顺序有误 ' + id + '。');
    }
    stack.length = depth;
    stack.push({ id, level });
    if (!depth) {
      chapter = { id, title, units: [] };
      chapters.push(chapter);
      current = null;
    } else if (depth === 1) {
      section = { id, level };
      current = { id, title, headings: [title] };
      chapter.units.push(current);
    } else if (depth === 2 && (parent === '3.3' || parent === '3.4')) {
      // The first module carries the parent heading and any introduction, exactly once.
      const headings = current.id === parent ? chapter.units.pop().headings : [];
      current = { id, title, headings: [...headings, title] };
      chapter.units.push(current);
    } else {
      current.headings.push(title);
    }
  });
  if (inMath) throw new Error('提纲公式块未闭合。');
  if (!chapters.length) throw new Error('提纲中未找到带编号的 Markdown 章标题。');
  const empty = chapters.find(c => !c.units.length);
  if (empty) throw new Error('请在「' + empty.title + '」下列出带编号的小节。');
  return chapters;
}
