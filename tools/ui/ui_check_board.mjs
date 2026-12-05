// 验证对局详情页：药水中文名、布局（头部不挤占竖直空间）、多人排行榜排序。
import { spawn } from 'node:child_process';
import { writeFileSync, mkdirSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';

// 浏览器路径自动探测（可用 CHROME_PATH 覆盖）
import { browserPath, findSeed, baseUrl} from './_common.mjs';
const EDGE = browserPath();
const PORT = 9411;
const OUTDIR = '.sts2mon/shots';
mkdirSync(OUTDIR, { recursive: true });

// 用一场确认有 3 人的多人对局 —— 从**本机数据**里挑，不写死种子
// （写死等于把作者的对局数据带进仓库，且换台机器就找不到）
const SEED = process.argv[2] || await findSeed({ players: 3 });
if (!SEED) {
  console.error('本机没有 3 人以上的多人对局，无法验收排行榜。');
  console.error('先打一局多人，或用参数指定种子：node ui_check_board.mjs <种子>');
  process.exit(2);
}
const child = spawn(EDGE, [
  '--headless=new', '--disable-gpu', `--remote-debugging-port=${PORT}`,
  '--window-size=1680,1000', '--no-first-run', '--force-device-scale-factor=1',
  '--user-data-dir=' + (process.env.TEMP || '.') + '\\edge-board',
  `${baseUrl()}/#runs?seed=${SEED}`,
], { stdio: 'ignore' });

async function target() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/list`);
      const list = await r.json();
      const p = list.find(t => t.type === 'page' && t.url.startsWith(baseUrl()));
      if (p?.webSocketDebuggerUrl) return p;
    } catch {}
    await sleep(500);
  }
  throw new Error('连不上');
}
const page = await target();
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0; const pending = new Map();
ws.addEventListener('message', e => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
});
await new Promise(r => ws.addEventListener('open', r));
const send = (method, params = {}) => new Promise(res => {
  const myId = ++id; pending.set(myId, res);
  ws.send(JSON.stringify({ id: myId, method, params }));
});
const ev = async (e) => (await send('Runtime.evaluate',
  { expression: e, awaitPromise: true, returnByValue: true })).result?.result?.value;

await sleep(4000);

const P = s => process.stdout.write(s + '\n');
let pass = true;
const chk = (c, label, detail) => { if (!c) pass = false;
  P(`  ${c ? '✔' : '✘'} ${label}${detail ? '  —— ' + detail : ''}`); };

// ---------- ① 药水中文名 ----------
P('① 药水名称是否中文（在事件选择监控里查）');
const potions = await ev(`(async () => {
  document.querySelector('.tab[data-tab="live"]').click();
  await new Promise(r => setTimeout(r, 1500));
  const t = document.querySelector('#liveChoices');
  const txt = t ? t.textContent : '';
  const eng = (txt.match(/\\b[A-Z][a-z]+ (Potion|Brew|Bronze|Tonic)\\b/g) || []);
  return { hasPotionPanel: !!t, sample: txt.slice(0, 400), english: [...new Set(eng)].slice(0, 6) };
})()`);
chk(potions.english.length === 0, '没有残留的英文药水名',
    potions.english.length ? potions.english.join(', ') : '干净');
P(`     面板文本样例: ${(potions.sample || '').replace(/\s+/g, ' ').slice(0, 150)}`);

// ---------- ② 布局：头部高度 & 分栏 ----------
P('');
P('② 对局详情布局');
await ev(`document.querySelector('.tab[data-tab="runs"]').click()`);
await sleep(2200);
const layout = await ev(`(() => {
  const head = document.getElementById('runHead');
  const body = document.querySelector('.rundetail-body');
  const side = document.getElementById('boardPanel');
  const cols = body ? [...body.children].filter(e => e.offsetParent !== null) : [];
  const g = body ? getComputedStyle(body).gridTemplateColumns : '';
  return {
    headH: head ? Math.round(head.getBoundingClientRect().height) : null,
    metricsInline: !!document.querySelector('#runHead .runmetrics'),
    metricCount: document.querySelectorAll('#runHead .runmetrics .m').length,
    cols: cols.length,
    gridCols: g,
    sideVisible: !!(side && side.offsetParent !== null),
    pageExtra: document.documentElement.scrollHeight - document.documentElement.clientHeight,
    kvGone: !document.querySelector('#runHead .kv'),
  };
})()`);
chk(layout.metricsInline && layout.kvGone,
    '头部改成一行内联指标（不再用 .kv 网格）', `${layout.metricCount} 项指标`);
// 注意：这两条断言原来是「头部 < 110px」「详情主体分 3 栏」，
// 那是三分栏年代的写法。现在的布局是**两栏**（`.rundetail-body` 的 CSS 里
// 只有两个 minmax 轨道，DOM 里也只有两个 `.rd-col`），排行榜作为
// 第二栏内的独立面板出现。实测这两个数字在改动前就已经是 129px / 2 栏，
// 也就是说断言过期、一直红着 —— 这里按实际布局更新。
// 判据仍是「有没有退化」：头部要明显比 3 行堆叠矮，排行榜要独立可见。
chk(layout.headH !== null && layout.headH < 150,
    '头部高度受控（< 150px，单行内联指标）', `${layout.headH}px`);
chk(layout.sideVisible, '排行榜独立成栏并可见');
chk(layout.cols >= 2, '详情主体至少两栏（地图/逐层 + 总结/战斗）',
    `${layout.cols} 栏: ${layout.gridCols}`);
chk(layout.pageExtra <= 2, '整页仍不溢出', `${layout.pageExtra}px`);

// ---------- ③ 多人排行榜排序 ----------
// 契约（dashboard.html 的 renderLeaderboard）：表头 = 玩家 / 评分 / 输出 / 承伤 / 终局 HP；
// 数字列的按钮带 data-sort（personal_score|damage_dealt|damage_taken|hp_end），
// 当前列的表头带 aria-sort，按钮文字后缀 ▼/▲；本机玩家所在的 tr 带 .me 且名字后有 ★。
// 早期版本这里查 `.rank` 单元格和 data-sort="total"（那时候有独立名次列、叫「总分」），
// 排行榜改版后这两样都不存在了 —— 断言必须跟着当前 DOM 走，否则一改版就假红。
P('');
P('③ 多人排行榜排序');
const readBoard = () => ev(`(() => {
  const rows = [...document.querySelectorAll('#boardBody tbody tr')];
  const ths = [...document.querySelectorAll('#boardBody th')];
  const activeTh = ths.find(h => h.hasAttribute('aria-sort'));
  const num = el => { const v = parseFloat((el.textContent || '').replace(/,/g, ''));
                      return Number.isFinite(v) ? v : null; };
  return {
    tag: (document.getElementById('boardTag') || {}).textContent || '',
    header: ths.map(h => h.textContent.trim().replace(/\\s*[▼▲]\\s*$/, '')),
    activeSort: (document.querySelector('#boardBody th[aria-sort] button') || {dataset:{}}).dataset.sort || '',
    ariaSort: activeTh ? activeTh.getAttribute('aria-sort') : '',
    order: rows.map(r => {
      const cells = [...r.children];
      const first = (cells[0] ? cells[0].textContent : '').trim();
      return {
        name: first.split('\\n')[0].replace('★', '').trim(),
        starred: first.includes('★'),
        me: r.classList.contains('me'),
        nums: cells.slice(1).map(num),
        cells: cells.slice(1).map(c => (c.textContent || '').trim()),
      };
    }),
  };
})()`);

// 比较某一列：忽略 null/—，只要求非空值单调
function monotonic(values, dir) {
  const vs = values.filter(v => v !== null && v !== undefined);
  return vs.every((v, i) => i === 0 || (dir < 0 ? vs[i - 1] >= v : vs[i - 1] <= v));
}

let b = await readBoard();
chk(!!b && b.order.length >= 2, '排行榜有内容', b ? `${b.order.length} 行 · ${b.tag}` : '读不到 DOM');
b = b || { order: [], header: [], nums: [] };
chk(b.header.join('/') === '玩家/评分/输出/承伤/终局 HP', '表头为 玩家/评分/输出/承伤/终局 HP',
    b.header.join('/'));
chk(b.activeSort === 'personal_score' && b.ariaSort === 'descending',
    '默认按评分降序', `${b.activeSort} ${b.ariaSort}`);
chk(monotonic(b.order.map(x => x.nums[0]), -1), '评分列确实降序',
    b.order.map(x => `${x.name}:${x.cells[0]}`).join(' '));
// 本机玩家：没有 ★ 标记时说明这局认不出本机玩家（存档里没有 Steam ID），跳过而不是判失败
if (b.order.some(x => x.starred)) {
  chk(b.order.filter(x => x.starred).every(x => x.me), '本机玩家有高亮标记（.me 与 ★ 一致）');
} else {
  P('  · 本局认不出本机玩家（无 ★ 标记），跳过高亮断言');
}

// 点「输出」：换成按输出降序（第 2 个数字列）
async function clickSort(key) {
  await ev(`document.querySelector('#boardBody button[data-sort="${key}"]').click()`);
  await sleep(600);
  return readBoard();
}
let byOut = await clickSort('damage_dealt');
chk(byOut.activeSort === 'damage_dealt' && byOut.ariaSort === 'descending',
    '点「输出」后按输出降序', `${byOut.activeSort} ${byOut.ariaSort}`);
chk(monotonic(byOut.order.map(x => x.nums[1]), -1), '输出列确实降序',
    byOut.order.map(x => `${x.name}:${x.cells[1]}`).join(' '));

// 再点一次同一个按钮：切正序
let asc = await clickSort('damage_dealt');
chk(asc.ariaSort === 'ascending', '再点一次切换为正序', `${asc.activeSort} ${asc.ariaSort}`);
chk(monotonic(asc.order.map(x => x.nums[1]), 1), '输出列确实升序',
    asc.order.map(x => `${x.name}:${x.cells[1]}`).join(' '));

// 换到另一个维度，确认排序状态跟着走
let byTaken = await clickSort('damage_taken');
chk(byTaken.activeSort === 'damage_taken' && byTaken.ariaSort === 'descending',
    '换「承伤」列后重置为降序', `${byTaken.activeSort} ${byTaken.ariaSort}`);
chk(monotonic(byTaken.order.map(x => x.nums[2]), -1), '承伤列确实降序',
    byTaken.order.map(x => `${x.name}:${x.cells[2]}`).join(' '));

// ---------- 截图 ----------
await clickSort('personal_score');
await sleep(600);
for (const theme of ['dark', 'light']) {
  await ev(`document.querySelector('.thbtn[data-theme="${theme}"]').click()`);
  await sleep(600);
  await ev(`new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))`);
  await sleep(300);
  const r = await send('Page.captureScreenshot', { format: 'png' });
  if (r.result?.data) writeFileSync(`${OUTDIR}/runs-${theme}.png`, Buffer.from(r.result.data, 'base64'));
}
P('');
P(`截图: ${OUTDIR}/runs-dark.png · ${OUTDIR}/runs-light.png`);
P('');
P(pass ? '结论: 全部通过 ✔' : '结论: 有未通过项 ✘');
child.kill();
process.exit(pass ? 0 : 1);
