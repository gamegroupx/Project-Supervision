#!/usr/bin/env node
// 可玩空间可达性校验器模板（G-PLAYABLE · 零依赖）
// 复制为 scripts/validate-maps.mjs → 只改顶部 CONFIG（地图源 + 真实物理适配器）→ node scripts/validate-maps.mjs
//
// 它证明什么（见 game-engineering-methodology › 可玩空间设计规范 / 以玩家视角证明）：
//   「每张盘面：所有可站立格从出生点可达（全模式）+ 每个目标只用自然输入也能到」
//   —— 静态寻路、公式估算、手绘示意都不算数；必须用项目真实物理（固定步长离散积分）做 BFS。
// 退出码：0 全部通过 · 1 有盘面不通过 · 2 未配置（缺地图或未接物理 —— 不会假绿）
//
// 地图格式：rows 为字符串数组，'#' 实心、'.' 空（可按项目改 CONFIG.solid）
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');

const CONFIG = {
  // ① 地图来源：mapsFile（JSON: [{ "id": "...", "rows": ["####", ...] }]）或直接填 maps
  mapsFile: '', // 例：'tools/maps.json'
  maps: [], // [{ id: 'room0-slot0', rows: [...] }]
  // ② 出生站格（站在该格，脚下必须是实心）与目标格
  spawn: { x: 1, y: 9 },
  goals: [
    { x: 16, y: 9, name: '目标1' },
    { x: 18, y: 9, name: '目标2' },
  ],
  // ③ 输入策略集：自然集 = 业余玩家随手能做出来的操作（硬门）；全模式集另含精细输入（只作可达上限）
  naturalPolicies: ['hold', 'run', 'walkoff'],
  fullPolicies: ['hold', 'late', 'late14', 'run', 'walkoff'],
  // ④ 要求：全部可站立格在全模式下可达（无孤岛/死袋）；可选更严：全部可站立格也要自然可达
  requireAllCells: true,
  requireAllCellsNatural: false,
  // ⑤ 实心判定（按项目改；越界按实心处理）
  solid(rows, x, y) {
    if (x < 0 || y < 0 || y >= rows.length || x >= rows[0].length) return true;
    return rows[y][x] === '#';
  },
  // ⑥ ⚠️ 必须替换为项目真实物理：模拟一次「从 from 站格出发」的移动，返回落地起止格 {x,y} 或 null（掉出/死亡/未落地）
  //    from：{x,y} 站格；dir：-1 左 / +1 右；policy：输入策略名
  //    典型策略（按你的控制器照搬；必须与线上使用同一份物理代码 + 固定 1/60 步长）：
  //      hold    ：起跳帧按下跳并按住方向（原地满跳）
  //      run     ：先按住 dir 助跑若干帧，再按下跳
  //      walkoff ：不跳，直接朝 dir 走落平台（短落差）
  //      late    ：起跳后延迟若干帧再给方向（精细输入，只进全模式）
  //      late14  ：延迟更久的精细输入（同上）
  //    实现提示：从站格脚底位置起一个真实 Player/控制器（无头 Game 更好），逐帧 update(1/60)，
  //              命中「落地」事件后返回 Math.floor(px / TILE), Math.floor((py + HALF_H) / TILE) - 1。
  simulateJump: null, // (map, from, dir, policy) => ({x,y}|null)
};

function loadMaps() {
  if (Array.isArray(CONFIG.maps) && CONFIG.maps.length) return CONFIG.maps;
  if (CONFIG.mapsFile) {
    const p = join(ROOT, CONFIG.mapsFile);
    if (existsSync(p)) return JSON.parse(readFileSync(p, 'utf8'));
  }
  return [];
}

function makeStandable(rows) {
  const H = rows.length;
  const W = rows[0].length;
  const solid = (x, y) => CONFIG.solid(rows, x, y);
  // 可站立格 = 该格非实心 且 正下方实心（角色比 1 格高时，在这里追加净空判定：上方若干格也须非实心）
  const standable = (x, y) => x >= 0 && y >= 0 && x < W && y < H && !solid(x, y) && solid(x, y + 1);
  return { H, W, solid, standable };
}

function bfs(cells, adj, start) {
  const vis = new Set([`${start.x},${start.y}`]);
  const queue = [start];
  while (queue.length) {
    const cur = queue.shift();
    for (const n of adj.get(`${cur.x},${cur.y}`) || []) {
      const k = `${n.x},${n.y}`;
      if (!vis.has(k)) {
        vis.add(k);
        queue.push(n);
      }
    }
  }
  return vis;
}

function checkMap(map) {
  const rows = map.rows || [];
  const { standable } = makeStandable(rows);
  const cells = [];
  for (let y = 0; y < rows.length - 1; y++) {
    for (let x = 0; x < rows[0].length; x++) if (standable(x, y)) cells.push({ x, y });
  }
  const cellSet = new Set(cells.map((c) => `${c.x},${c.y}`));
  const problems = [];

  const spawn = CONFIG.spawn;
  if (!cellSet.has(`${spawn.x},${spawn.y}`)) {
    problems.push(`出生格 (${spawn.x},${spawn.y}) 不是可站立格`);
    return { id: map.id, cells: cells.length, problems };
  }
  for (const g of CONFIG.goals) {
    if (!cellSet.has(`${g.x},${g.y}`)) problems.push(`目标「${g.name}」(${g.x},${g.y}) 不是可站立格`);
  }

  function buildAdj(policies) {
    const adj = new Map();
    const cache = new Map();
    for (const c of cells) {
      const list = [];
      for (const dx of [-1, 1]) {
        const n = { x: c.x + dx, y: c.y };
        if (cellSet.has(`${n.x},${n.y}`)) list.push(n);
      }
      const seen = new Set(list.map((n) => `${n.x},${n.y}`));
      for (const dir of [-1, 1]) {
        for (const policy of policies) {
          const key = `${c.x},${c.y},${dir},${policy}`;
          let to = cache.get(key);
          if (to === undefined) {
            to = CONFIG.simulateJump(map, c, dir, policy);
            cache.set(key, to);
          }
          if (!to) continue;
          const k = `${to.x},${to.y}`;
          if (k !== `${c.x},${c.y}` && cellSet.has(k) && !seen.has(k)) {
            seen.add(k);
            list.push(to);
          }
        }
      }
      adj.set(`${c.x},${c.y}`, list);
    }
    return adj;
  }

  const visFull = bfs(cells, buildAdj(CONFIG.fullPolicies), spawn);
  const visNat = bfs(cells, buildAdj(CONFIG.naturalPolicies), spawn);

  for (const g of CONFIG.goals) {
    const k = `${g.x},${g.y}`;
    if (cellSet.has(k)) {
      if (!visFull.has(k)) problems.push(`目标「${g.name}」(${g.x},${g.y}) 全模式不可达`);
      if (!visNat.has(k)) problems.push(`目标「${g.name}」(${g.x},${g.y}) 自然输入不可达（只靠精细输入能到 ≠ 玩家能到）`);
    }
  }
  if (CONFIG.requireAllCells) {
    const unreach = cells.filter((c) => !visFull.has(`${c.x},${c.y}`));
    if (unreach.length) {
      problems.push(`孤岛/死袋：${unreach.length} 个可站立格全模式不可达 → ${unreach.slice(0, 10).map((c) => `(${c.x},${c.y})`).join(' ')}${unreach.length > 10 ? ' …' : ''}`);
    }
    if (CONFIG.requireAllCellsNatural) {
      const unreachN = cells.filter((c) => !visNat.has(`${c.x},${c.y}`));
      if (unreachN.length) {
        problems.push(`自然输入不可达的可站立格 ${unreachN.length} 个 → ${unreachN.slice(0, 10).map((c) => `(${c.x},${c.y})`).join(' ')}${unreachN.length > 10 ? ' …' : ''}`);
      }
    }
  }
  return { id: map.id, cells: cells.length, natural: visNat.size, full: visFull.size, problems };
}

const maps = loadMaps();
if (!maps.length || typeof CONFIG.simulateJump !== 'function') {
  console.error('✗ playability-bfs 未配置：请在 CONFIG 填 maps/mapsFile 并把 simulateJump 接到项目真实物理（见文件头注释）。');
  console.error('  （未配置时以 exit 2 退出，不会假绿；配置好后由 verify / governance-gates 的 customChecks 调用。）');
  process.exit(2);
}

let bad = 0;
console.log(`\n== 可玩空间可达性（真实物理 BFS · ${maps.length} 张盘面）==`);
for (const m of maps) {
  const r = checkMap(m);
  if (r.problems && r.problems.length) {
    bad++;
    console.log(`  ✗ ${r.id}  [可站格 ${r.cells}]`);
    for (const p of r.problems) console.log(`      - ${p}`);
  } else {
    console.log(`  ✓ ${r.id}  可站格 ${r.cells} · 自然可达 ${r.natural}/${r.cells} · 全模式可达 ${r.full}/${r.cells}`);
  }
}
console.log(`\n结果：${maps.length - bad} / ${maps.length} 张通过`);
if (bad) {
  console.log('阻断：先修地形/物理参数（可达性是设计前提，不靠玩家技巧兜底）');
  process.exit(1);
}
