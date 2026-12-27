// A read-only gate. No file in the vault is written by this command.
import { lstatSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { verifyBook } from '../thesis-book/flow.mjs';
import { verifyUnit } from './flow.mjs';
import { read } from './review.mjs';

try {
  const root = process.cwd();
  const runs = join(root, 'thesis-runs');
  const folder = resolve(process.argv[2] || '');
  if (process.argv.length !== 3 || dirname(folder) !== runs || !/^flow-[\w-]+$/.test(basename(folder))
      || !lstatSync(runs).isDirectory() || !lstatSync(folder).isDirectory()) {
    throw new Error('请从仓库根目录传入唯一的顶层 thesis-runs/flow-… 任务目录。');
  }
  const receipt = read(join(folder, 'approved.json'));
  if (Array.isArray(receipt.units)) {
    const units = verifyBook(folder, root, receipt);
    for (const { id, attempt, version } of units) {
      console.log(join(folder, 'unit-' + id + '-' + attempt, 'v' + version, 'draft.md'));
    }
  } else {
    if (receipt.scope !== basename(folder)) throw new Error('该稿件属于其他任务或仍需上层审批。');
    console.log(join(verifyUnit(folder, root, receipt).dir, 'draft.md'));
  }
  console.log('通过版本与文件复核。写回前仍须取得作者授权并核对目标笔记。');
} catch (error) {
  console.error('暂停写回。' + error.message);
  process.exitCode = 1;
}
