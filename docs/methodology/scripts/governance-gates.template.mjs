#!/usr/bin/env node
// 治理门禁模板（零依赖 · 本地 / CI / pre-commit 通用）
// 用法：拷到项目 scripts/governance-gates.mjs → 只改下面的 CONFIG → node scripts/governance-gates.mjs
// 约定：每个检查 = 一条「规范 → 可执行断言」；任一 BLOCK 失败 exit 1。
// 新增门禁 = 往 CONFIG 加一行规则 / 往 forbiddenPatterns 加一行（每次事故修完必加一条）。
// 内置：G-ARCH-1 分层 / G-SSOT-1,2 单一来源 / G-NOCOPY 反模式 / G-ASSET 素材引用 /
//       G-ART-DIMS 像素尺寸契约 / G-AUDIO-QA 音频质检清单 / G-TOUCH 触屏文案 / G-SAVE 存档同步 /
//       G-TEST 守卫文件 / G-CUSTOM 项目自带校验器（如 G-PLAYABLE 真实物理可达性）。
// opt-in 段落（artDims / audioQa / touchCopy / customChecks）CONFIG 留空即跳过。
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..'); // 脚本放在 <repo>/<app>/scripts/ 时指到 <app>
const CONFIG = {
  srcDir: 'src', // 客户端/业务源码目录
  srcExts: ['.ts', '.js'], // 按项目改：.ts / .tsx / .js / .mjs / .cs / .gd …
  // G-ARCH-1 分层依赖方向：低层不得依赖高层。路径为「相对 import 说明符」前缀；按项目改目录名
  layers: [
    {
      from: 'src/core/',
      forbid: ['../render/', '../ui/', '../platform/', '../cloud/', '../app', '../audio', '../ads/', '../track'],
      why: 'core 必须可无头运行（无渲染、无平台、无 IO），多端复用与无头测试的前提',
    },
    {
      from: 'src/cloud/',
      forbid: ['../app', '../render/', '../platform/browser', '../platform/<端实现>'],
      allowTypeOnly: ['../ui/'],
      why: 'cloud 只依赖 core + 平台契约类型；不得触碰渲染/具体平台实现',
    },
    {
      from: 'src/platform/',
      forbid: ['../ui/', '../render/', '../app'],
      why: 'platform 是最底层适配，不得反向依赖表现层',
    },
  ],
  // G-SSOT-1/2 数值单一来源：Owner 定义常量，镜像文件只允许同名常量并用 parity 测试守护
  ssot: {
    owner: 'src/core/data.ts', // 数值/公式唯一 Owner
    mirrors: ['rules/rules.js'], // 跨端镜像（可多个）；为空数组表示单端项目只查「常量唯一」
    parityTest: 'tests/parity.test.ts', // 同源守卫测试（须引用 rules 镜像与 localCloud/本地模拟）
    parityMustMention: ['rules.js', 'localCloud'], // parity 测试必须出现的关键词（按项目改）
    scanAlso: ['rules/handler.js', 'server/server.js'], // 额外参与「常量字面量重复」扫描的文件
    pureMirrorNoRequire: ['rules/rules.js'], // 必须零依赖、可被 Function 壳求值的镜像
  },
  // G-NOCOPY 反模式黑名单：把历史事故固化成检查器。allow = 允许出现的前缀；only = 只检查该文件
  forbiddenPatterns: [
    { re: /Math\.min\(\s*2\s*,\s*[^;\n]*room_type|room_type[^;\n]*Math\.min\(\s*2\b/, why: '疑似遗留枚举钳制（新枚举被旧上限截断）——上限必须从表派生', allow: [] },
    { re: /\bnew Audio\(/, why: '浏览器 Audio 只允许在音频适配层使用（小游戏/小程序无 DOM）', allow: ['src/audio.ts'] },
    { re: /globalThis as any\)\.(tt|wx|uni)\b/, why: '平台全局对象只能在 platform/ ads/ audio/ 访问（业务层走 Platform 接口）', allow: ['src/platform/', 'src/ads.ts', 'src/audio.ts'] },
    { re: /\brequire\(/, why: '规则镜像必须零依赖纯函数（parity 测试用 Function 壳求值）', allow: [], only: ['rules/rules.js'] },
  ],
  // G-ASSET 素材引用 0 缺失：代码中的资源 key 必须在素材目录里有对应文件
  assets: {
    artDir: 'public/assets/art', // 美术 png 目录（可多个，按项目改）
    vfxDir: 'public/assets/vfx', // 特效帧目录（每个特效一个子目录 + spritesheet.png）
    audioDir: 'public/assets/audio', // 音频 mp3 目录
    artRefRe: /(?:ui\.image|tintedImg|\.img|image)\(\s*'([a-z0-9_]+)'/g,
    sfxRe: /\bsfx_[a-z_]+/g,
    vfxRe: /\bvfx_[a-z_]+/g,
  },
  // G-ART-DIMS 像素资产尺寸契约（opt-in，留空 manifest 即跳过）：
  //   清单 JSON { "<文件名>.png": "宽x高" }（可按目录分组或共用一份，按项目起名）；多目录镜像逐文件 md5 一致。
  //   原因：渲染常按贴图实际宽高当逻辑尺寸 / 九宫格固定边距 —— 尺寸是公共 API，改尺寸先 grep 依赖。
  artDims: {
    manifest: '', // 例：'tools/asset_dims.json'
    dirs: [], // 例：['assets/art', 'public/assets/art']
    mirrorCheck: true,
  },
  // G-AUDIO-QA 音频质检清单（opt-in，manifest 留空即跳过）：
  //   清单由 tools/audio_qa（scripts/audio-qa.template.py）生成：
  //   [{ "name":"bgm_x", "kind":"bgm", "lufs":-18.2, "peak_db":-1.5, "seconds":29.1, "loop_ok":true, "file":"bgm_x.mp3" }, ...]
  audioQa: {
    manifest: '', // 例：'tools/audio_qa.json'
    dir: '', // 例：'public/assets/audio'
    bgmLufs: [-19, -17], // BGM 综合响度区间（默认 -18 ±1 LUFS）
    sfxPeakDb: [-4, -2], // SFX 峰值区间（默认 -3 dBFS ±0.5，含 0.5 余量）
    minBytes: 1024,
  },
  // G-TOUCH 触屏优先（opt-in，forbid 为空即跳过）：手机游戏不得有「键盘专属」提示文案 / 键帽徽标
  touchCopy: {
    exts: ['.ts', '.tsx', '.js', '.jsx', '.json'],
    forbid: [], // 例：[/按\s*[A-Z]\s*键/, /（或键盘/, /\bpress\s+[A-Z]\s+to\b/i]
    allow: [], // 允许出现的前缀（如 'src/platform/', 'scripts/', 'tools/'）
  },
  // G-CUSTOM 项目自带校验器（opt-in，空数组即跳过）：例——真实物理地图可达性 / 确定性回放 / 旧数据兜底回归
  //   { id: 'G-PLAYABLE', cmd: ['node', 'scripts/validate-maps.mjs'], why: '真实物理 BFS：全可站格 + 自然输入可达' }
  customChecks: [],
  // G-SAVE 存档字段同步：owner 的 toProfile() 顶层字段必须出现在每个 consumers 文件
  profileSync: {
    owner: 'src/core/save.ts',
    profileRe: /toProfile\(\): PlayerProfile \{([\s\S]*?)\n    \};/,
    keyRe: /^      ([a-z_]+):/gm,
    consumers: ['rules/handler.js', 'src/cloud/localCloud.ts'],
  },
  // G-TEST 必备守卫文件（缺一个 = 测试金字塔缺一层）
  requiredFiles: ['tests/parity.test.ts', 'cloud/tests/cloud.test.js', 'server/server.test.js', 'tools/sim_economy.py'],
};

let pass = 0;
const fails = [];
function ok(id, msg) {
  pass++;
  console.log(`  ✓ ${id} ${msg}`);
}
function bad(id, msg, items) {
  fails.push(id);
  console.log(`  ✗ ${id} ${msg}`);
  for (const it of items.slice(0, 12)) console.log(`      - ${it}`);
  if (items.length > 12) console.log(`      … 共 ${items.length} 处`);
  console.log(`      → 阻断：修复后再提交（改 CONFIG 豁免需在 PR 写明理由并记台账）`);
}
function walk(dir, exts, out = []) {
  if (!existsSync(dir)) return out;
  for (const name of readdirSync(dir)) {
    if (name === 'node_modules' || name.startsWith('.')) continue;
    const p = join(dir, name);
    const st = statSync(p);
    if (st.isDirectory()) walk(p, exts, out);
    else if (exts.some((e) => p.endsWith(e))) out.push(p);
  }
  return out;
}
const rel = (p) => relative(ROOT, p).replace(/\\/g, '/');
const read = (p) => readFileSync(p, 'utf8');

console.log(`\n== 治理门禁（${ROOT}）==`);

// ---------------- G-ARCH-1 分层依赖
{
  const srcFiles = walk(join(ROOT, CONFIG.srcDir), CONFIG.srcExts);
  const violations = [];
  for (const f of srcFiles) {
    const r = rel(f);
    for (const layer of CONFIG.layers) {
      if (!r.startsWith(layer.from)) continue;
      const txt = read(f);
      const re = /from\s+'([^']+)'/g;
      let m;
      while ((m = re.exec(txt))) {
        const spec = m[1];
        if (!spec.startsWith('.')) continue;
        const hit = layer.forbid.find((b) => spec.startsWith(b));
        if (!hit) continue;
        const before = txt.slice(Math.max(0, m.index - 220), m.index);
        const typeOnly = /import\s+type\s+[\s\S]*$/.test(before) && !/;\s*$/.test(before);
        if (typeOnly && (layer.allowTypeOnly || []).some((a) => spec.startsWith(a))) continue;
        violations.push(`${r}: import '${spec}'（${layer.why}）`);
      }
    }
  }
  if (violations.length) bad('G-ARCH-1', '分层依赖被打破', violations);
  else ok('G-ARCH-1', `分层依赖干净（${srcFiles.length} 个源文件）`);
}

// ---------------- G-SSOT-1 单源结构 + 镜像纯净
{
  const problems = [];
  if (!existsSync(join(ROOT, CONFIG.ssot.owner))) problems.push(`缺少数值 Owner：${CONFIG.ssot.owner}`);
  for (const m of CONFIG.ssot.mirrors) if (!existsSync(join(ROOT, m))) problems.push(`缺少镜像常量表：${m}`);
  if (CONFIG.ssot.mirrors.length) {
    const parity = join(ROOT, CONFIG.ssot.parityTest);
    if (!existsSync(parity)) problems.push(`缺少同源守卫测试：${CONFIG.ssot.parityTest}`);
    else {
      const pt = read(parity);
      for (const kw of CONFIG.ssot.parityMustMention) if (!pt.includes(kw)) problems.push(`parity 测试未覆盖 ${kw}`);
    }
  }
  if (problems.length) bad('G-SSOT-1', '单一事实来源结构不完整', problems);
  else ok('G-SSOT-1', '数值 Owner + 镜像 + parity 守卫齐全');
}

// ---------------- G-SSOT-2 常量只在 Owner（或其显式镜像/别名）里定义
{
  const ownerTxt = read(join(ROOT, CONFIG.ssot.owner));
  const names = [...ownerTxt.matchAll(/export const ([A-Z][A-Z0-9_]{1,})\s*=\s*(?:-?\d|'|")/g)].map((m) => m[1]);
  const uniq = [...new Set(names)];
  const allowed = new Set([CONFIG.ssot.owner, ...CONFIG.ssot.mirrors]);
  const targets = [
    ...walk(join(ROOT, CONFIG.srcDir), CONFIG.srcExts),
    ...CONFIG.ssot.scanAlso.map((r) => join(ROOT, r)),
    ...walk(join(ROOT, 'server'), ['.js', '.ts']),
  ].filter((f) => existsSync(f) && !allowed.has(rel(f)));
  const hits = [];
  for (const f of targets) {
    const txt = read(f);
    for (const n of uniq) {
      // 只拦「字面量重定义」；别名（const X = rules.X / data.X）允许
      const re = new RegExp(`(?:export\\s+)?const\\s+${n}\\s*=\\s*(?:-?\\d|'|")`);
      if (re.test(txt)) hits.push(`${rel(f)}: 重复定义常量 ${n}（Owner 是 ${CONFIG.ssot.owner}）`);
    }
  }
  if (hits.length) bad('G-SSOT-2', '数值常量在 Owner 之外被重新定义（重复造轮子）', hits);
  else ok('G-SSOT-2', `常量唯一性通过（${uniq.length} 个数值常量只在 Owner / 镜像中定义）`);
}

// ---------------- G-NOCOPY 反模式扫描
{
  const files = [
    ...walk(join(ROOT, CONFIG.srcDir), CONFIG.srcExts),
    ...CONFIG.ssot.mirrors.map((m) => join(ROOT, m)),
    ...CONFIG.ssot.scanAlso.map((r) => join(ROOT, r)),
    ...walk(join(ROOT, 'server'), ['.js', '.ts']),
  ].filter((f) => existsSync(f));
  const uniqFiles = [...new Set(files)];
  const hits = [];
  for (const rule of CONFIG.forbiddenPatterns) {
    for (const f of uniqFiles) {
      const r = rel(f);
      if (rule.only && !rule.only.includes(r)) continue;
      if ((rule.allow || []).some((a) => r.startsWith(a))) continue;
      if (rule.only) {
        if (rule.re.test(read(f))) hits.push(`${r}: ${rule.why}`);
        continue;
      }
      const lines = read(f).split('\n');
      for (let i = 0; i < lines.length; i++) {
        if (rule.re.test(lines[i])) hits.push(`${r}:${i + 1}: ${rule.why} → ${lines[i].trim().slice(0, 70)}`);
      }
    }
  }
  if (hits.length) bad('G-NOCOPY', '命中历史反模式检查器', hits);
  else ok('G-NOCOPY', `反模式扫描干净（${CONFIG.forbiddenPatterns.length} 类检查器）`);
}

// ---------------- G-ASSET 素材引用完整
{
  const { artDir, vfxDir, audioDir, artRefRe, sfxRe, vfxRe } = CONFIG.assets;
  const artFiles = new Set(existsSync(join(ROOT, artDir)) ? readdirSync(join(ROOT, artDir)).map((x) => x.replace(/\.png$/, '')) : []);
  const vfxFiles = new Set(existsSync(join(ROOT, vfxDir)) ? readdirSync(join(ROOT, vfxDir)) : []);
  const audioFiles = new Set(existsSync(join(ROOT, audioDir)) ? readdirSync(join(ROOT, audioDir)).map((x) => x.replace(/\.mp3$/, '')) : []);
  const srcFiles = walk(join(ROOT, CONFIG.srcDir), CONFIG.srcExts);
  const usedArt = new Set();
  const usedSfx = new Set();
  const usedVfx = new Set();
  for (const f of srcFiles) {
    const txt = read(f);
    for (const m of txt.matchAll(artRefRe)) usedArt.add(m[1]);
    for (const m of txt.matchAll(sfxRe)) usedSfx.add(m[0]);
    for (const m of txt.matchAll(vfxRe)) usedVfx.add(m[0]);
  }
  const problems = [];
  for (const a of usedArt) if (artFiles.size && !artFiles.has(a)) problems.push(`缺美术贴图：${a}.png`);
  for (const s of usedSfx) if (audioFiles.size && !audioFiles.has(s)) problems.push(`缺音效：${s}.mp3`);
  for (const v of usedVfx) if (vfxFiles.size && !vfxFiles.has(v)) problems.push(`缺特效帧目录：${v}/spritesheet.png`);
  if (problems.length) bad('G-ASSET', '代码引用了不存在的素材', problems);
  else ok('G-ASSET', `素材引用完整（art ${usedArt.size} / sfx ${usedSfx.size} / vfx ${usedVfx.size}）`);
}

// ---------------- G-ART-DIMS 像素资产尺寸契约 + 多目录镜像一致（opt-in）
{
  const cfg = CONFIG.artDims || {};
  const dirs = cfg.dirs || [];
  if (!cfg.manifest || !dirs.length) {
    ok('G-ART-DIMS', '未配置像素尺寸契约（artDims.manifest / dirs 留空，跳过）');
  } else {
    const problems = [];
    let dims = null;
    const mp = join(ROOT, cfg.manifest);
    if (!existsSync(mp)) problems.push(`缺少尺寸契约清单：${cfg.manifest}（格式 { "hero.png": "64x64", ... }）`);
    else {
      try {
        dims = JSON.parse(read(mp));
      } catch {
        problems.push(`${cfg.manifest} 不是合法 JSON`);
      }
    }
    if (dims && typeof dims === 'object') {
      const pngDims = (file) => {
        const buf = readFileSync(file);
        if (buf.length < 24 || buf.readUInt32BE(0) !== 0x89504e47) return null;
        return `${buf.readUInt32BE(16)}x${buf.readUInt32BE(20)}`;
      };
      const md5 = (file) => createHash('md5').update(readFileSync(file)).digest('hex');
      const listing = {};
      for (const d of dirs) {
        const dir = join(ROOT, d);
        if (!existsSync(dir)) {
          problems.push(`缺素材目录：${d}`);
          continue;
        }
        const files = readdirSync(dir).filter((x) => x.endsWith('.png'));
        listing[d] = files;
        for (const f of files) {
          const got = pngDims(join(dir, f));
          const want = dims[f];
          if (!want) problems.push(`${d}/${f}: 未在 ${cfg.manifest} 登记尺寸（新资产必须登记）`);
          else if (got !== want) problems.push(`${d}/${f}: 尺寸 ${got} ≠ 契约 ${want}`);
        }
        for (const f of Object.keys(dims)) if (!files.includes(f)) problems.push(`${d}: 缺少契约声明的 ${f}`);
      }
      if (cfg.mirrorCheck && dirs.length > 1) {
        const base = dirs[0];
        for (const d of dirs.slice(1)) {
          for (const f of listing[base] || []) {
            if (!(listing[d] || []).includes(f)) {
              problems.push(`${d}: 缺镜像文件 ${f}（${base} 有）`);
              continue;
            }
            if (md5(join(ROOT, base, f)) !== md5(join(ROOT, d, f))) problems.push(`${d}/${f}: 与 ${base} 字节不一致（镜像不同步）`);
          }
        }
      }
    }
    const uniq = [...new Set(problems)];
    if (uniq.length) bad('G-ART-DIMS', '像素资产尺寸契约 / 镜像不一致', uniq);
    else ok('G-ART-DIMS', `像素资产尺寸契约通过（${Object.keys(dims || {}).length} 张，${dirs.length} 个目录）`);
  }
}

// ---------------- G-AUDIO-QA 音频质检清单（opt-in）：BGM 响度/循环 + SFX 峰值 + 无静音残片 + 文件齐全
{
  const cfg = CONFIG.audioQa || {};
  if (!cfg.manifest || !cfg.dir) {
    ok('G-AUDIO-QA', '未配置音频质检清单（audioQa 留空，跳过）');
  } else {
    const problems = [];
    const mp = join(ROOT, cfg.manifest);
    const dir = join(ROOT, cfg.dir);
    let items = null;
    if (!existsSync(mp)) problems.push(`缺少音频质检清单：${cfg.manifest}（由 tools/audio_qa 生成）`);
    else {
      try {
        const j = JSON.parse(read(mp));
        if (Array.isArray(j)) items = j;
        else problems.push(`${cfg.manifest} 应为数组`);
      } catch {
        problems.push(`${cfg.manifest} 不是合法 JSON`);
      }
    }
    if (items && !existsSync(dir)) problems.push(`缺音频目录：${cfg.dir}`);
    if (items && existsSync(dir)) {
      const [lufsLo, lufsHi] = cfg.bgmLufs || [-19, -17];
      const [pkLo, pkHi] = cfg.sfxPeakDb || [-4, -2];
      const minBytes = Number.isFinite(cfg.minBytes) ? cfg.minBytes : 1024;
      const onDisk = new Set(readdirSync(dir).filter((x) => /\.(mp3|wav|ogg|m4a)$/i.test(x)));
      const listed = new Set();
      for (const it of items) {
        const file = String(it.file || '');
        if (!file) {
          problems.push(`清单条目缺 file 字段：${JSON.stringify(it).slice(0, 60)}`);
          continue;
        }
        listed.add(file);
        const fp = join(dir, file);
        if (!existsSync(fp)) {
          problems.push(`清单里的音频不存在：${cfg.dir}/${file}`);
          continue;
        }
        const size = statSync(fp).size;
        if (size < minBytes) problems.push(`${file}: 体积 ${size}B 过小（疑似静音/空文件）`);
        if (it.kind === 'bgm') {
          const lufs = Number(it.lufs);
          if (!Number.isFinite(lufs) || lufs < lufsLo || lufs > lufsHi) problems.push(`${file}: BGM 响度 ${it.lufs} LUFS 不在 [${lufsLo}, ${lufsHi}]`);
          if (it.loop_ok === false) problems.push(`${file}: BGM 循环不合格（首尾静音/接缝跳变，见 audio_qa 报告）`);
        } else if (it.kind === 'sfx') {
          const pk = Number(it.peak_db);
          if (!Number.isFinite(pk) || pk < pkLo || pk > pkHi) problems.push(`${file}: SFX 峰值 ${it.peak_db} dBFS 不在 [${pkLo}, ${pkHi}]`);
          if (Number.isFinite(pk) && pk < -40) problems.push(`${file}: SFX 近乎静音（峰值 ${pk} dBFS）`);
        } else {
          problems.push(`${file}: kind 必须是 bgm 或 sfx（得到 ${it.kind}）`);
        }
      }
      for (const f of onDisk) if (!listed.has(f)) problems.push(`音频目录有未质检的文件：${f}（重跑 tools/audio_qa 刷新清单）`);
    }
    if (problems.length) bad('G-AUDIO-QA', '音频质检清单未通过', problems);
    else ok('G-AUDIO-QA', `音频质检通过（${(items || []).length} 条：BGM 响度/循环 + SFX 峰值）`);
  }
}

// ---------------- G-TOUCH 触屏优先：禁止键盘专属提示文案（opt-in）
{
  const cfg = CONFIG.touchCopy || {};
  const forbid = cfg.forbid || [];
  if (!forbid.length) {
    ok('G-TOUCH', '未配置触屏文案扫描（touchCopy.forbid 留空，跳过）');
  } else {
    const exts = cfg.exts || CONFIG.srcExts;
    const allow = cfg.allow || [];
    const files = walk(join(ROOT, CONFIG.srcDir), exts);
    const hits = [];
    for (const f of files) {
      const r = rel(f);
      if (allow.some((a) => r.startsWith(a))) continue;
      const lines = read(f).split('\n');
      for (let i = 0; i < lines.length; i++) {
        if (forbid.some((re) => re.test(lines[i]))) hits.push(`${r}:${i + 1}: 键盘专属提示（手机游戏请改触屏语言/手势按钮） → ${lines[i].trim().slice(0, 70)}`);
      }
    }
    if (hits.length) bad('G-TOUCH', '面向玩家的文案出现键盘专属提示', hits);
    else ok('G-TOUCH', `触屏文案扫描通过（${files.length} 个文件，${forbid.length} 类模式）`);
  }
}

// ---------------- G-SAVE 存档字段三端同步
{
  const { owner, profileRe, keyRe, consumers } = CONFIG.profileSync;
  const ownerPath = join(ROOT, owner);
  const problems = [];
  if (existsSync(ownerPath)) {
    const body = (read(ownerPath).match(profileRe) || ['', ''])[1];
    const keys = [...body.matchAll(keyRe)].map((m) => m[1]);
    if (!keys.length) problems.push(`无法从 ${owner} 的 toProfile() 解析字段（检查 profileRe 正则/格式）`);
    for (const c of consumers) {
      const cp = join(ROOT, c);
      if (!existsSync(cp)) {
        problems.push(`缺存档消费者文件：${c}`);
        continue;
      }
      const txt = read(cp);
      for (const k of keys) if (!new RegExp(`\\b${k}\\b`).test(txt)) problems.push(`${c} 缺少存档字段 ${k}（${owner} 已定义）`);
    }
  } else problems.push(`缺少存档 Owner：${owner}`);
  if (problems.length) bad('G-SAVE', '存档字段在服务端/本地模拟缺失（会静默丢档）', problems);
  else ok('G-SAVE', `存档字段三端同步（${(read(ownerPath).match(profileRe) || ['', ''])[1].match(keyRe)?.length ?? 0} 个字段）`);
}

// ---------------- G-TEST 守卫文件存在
{
  const missing = CONFIG.requiredFiles.filter((r) => !existsSync(join(ROOT, r)));
  if (missing.length) bad('G-TEST', '必备守卫文件缺失', missing);
  else ok('G-TEST', `必备守卫文件齐全（${CONFIG.requiredFiles.length} 个）`);
}

// ---------------- G-CUSTOM 项目自带校验器（opt-in）：如真实物理可达性 G-PLAYABLE、确定性回放、旧数据兜底
{
  const checks = CONFIG.customChecks || [];
  if (!checks.length) {
    ok('G-CUSTOM', '未配置项目自定义校验器（customChecks 留空，跳过）');
  } else {
    for (const c of checks) {
      const id = String(c.id || 'G-CUSTOM');
      const cmd = Array.isArray(c.cmd) ? c.cmd.map(String) : [];
      const why = String(c.why || '');
      if (!cmd.length) {
        bad(id, 'customChecks 条目缺 cmd', [JSON.stringify(c)]);
        continue;
      }
      try {
        const out = execFileSync(cmd[0], cmd.slice(1), { cwd: ROOT, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 180000 });
        const last = String(out || '').trim().split('\n').filter(Boolean).slice(-1)[0] || '';
        ok(id, `${why || cmd.join(' ')}${last ? `（${last.slice(0, 60)}）` : ''}`);
      } catch (e) {
        const detail = [String(e.stdout || ''), String(e.stderr || ''), String(e.message || '')]
          .join('\n')
          .trim()
          .split('\n')
          .filter(Boolean)
          .slice(-8);
        bad(id, `${why || '项目校验器未通过'}（${cmd.join(' ')}）`, detail.length ? detail : [`exit ${e.status ?? '?'}`]);
      }
    }
  }
}

console.log(`\n结果：${pass} 条门禁通过，${fails.length} 条阻断`);
if (fails.length) {
  console.log(`阻断项：${fails.join('、')} → 修复后重跑（见 supervision-methodology.md §6 门禁一览）`);
  process.exit(1);
}
