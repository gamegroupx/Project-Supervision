"""Embedded HTML pages for `supervision serve`: dashboard, register, project detail, library, settings.

Vanilla JS + fetch against /api/v1/*; no external assets, no CDN. 界面文案面向非专业读者，统一使用正式技术说明书语体：
严重程度显示为「拦截 / 提醒 / 人工确认 / 仅参考 / 检查出错」（对应 block/warn/review/advisory/error）；
配置动作统一为「绑定 / 解绑 / 删除」；机器出口统一称「发布前验收」（对应 pack/release/export 阶段的 gate 校验）。
"""

STYLE = """
/* ============================================================
   Project Supervision · VI 2.0
   画布 #f5f6f8 · 块面纯白 · 墨蓝文字 · 单一靛蓝强调 · 状态色只给状态
   ============================================================ */
:root {
  --bg:#f5f6f8; --surface:#ffffff; --well:#f8f9fb;
  --line:#e5e8ee; --line-2:#d2d8e2;
  --ink:#0f172a; --ink-2:#3f4a5c; --muted:#6b7689; --faint:#98a2b3;
  --brand:#3b5bdb; --brand-2:#5b7cfa; --brand-ink:#2b45b0; --brand-bg:#eef2ff; --brand-line:#c9d5fb;
  --red:#c92a2a; --red-bg:#fdeeee; --amber:#9a5b00; --amber-bg:#fdf3e2;
  --green:#147a45; --green-bg:#e7f6ee; --violet:#6d28d9;
  --gray-bg:#f1f3f7; --blue:#3b5bdb; --blue-bg:#eef2ff;
  --yellow:#9a5b00; --yellow-bg:#fdf3e2;
  --primary:#3b5bdb; --primary-bg:#eef2ff; --primary-line:#c9d5fb;
  --sh-1:0 1px 2px rgba(16,24,40,.04), 0 1px 3px rgba(16,24,40,.05);
  --sh-2:0 8px 24px -8px rgba(15,23,42,.14);
  --sh-pop:0 24px 56px -16px rgba(15,23,42,.32);
  --r-sm:6px; --r-md:8px; --r-lg:12px; --r-xl:16px;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;
  --fs-title:28px; --fs-h2:18.5px; --fs-h3:15.5px; --fs-body:15.5px; --fs-sub:14.5px; --fs-small:13.5px;
}
* { box-sizing:border-box; }
[hidden] { display:none !important; }
#approval-bar.has-apr { background:rgba(245,246,248,.94); -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px); border-radius:0 0 14px 14px; }
html { -webkit-text-size-adjust:100%; }
body { margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif; font-size:var(--fs-body); line-height:1.65; -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility; }
::selection { background:rgba(59,91,219,.18); }
:focus-visible { outline:2px solid var(--brand); outline-offset:2px; border-radius:var(--r-sm); }
input, select, textarea { accent-color:var(--brand); }
a { color:var(--brand); text-decoration:none; }
a:hover { color:var(--brand-ink); text-decoration:underline; }
code { font-family:var(--mono); font-size:13px; background:#f1f3f7; color:#28324a; padding:1.5px 6px; border-radius:5px; }
pre { background:#0f172a; color:#dbe4f0; padding:12px 14px; border-radius:var(--r-md); font:12px/1.6 var(--mono); overflow:auto; max-height:320px; white-space:pre-wrap; margin:8px 0; }
pre[hidden] { display:none; }

/* ---------- 顶栏 ---------- */
header { position:sticky; top:0; z-index:60; height:56px; padding:0 24px; display:flex; align-items:center; gap:12px; background:rgba(255,255,255,.92); -webkit-backdrop-filter:saturate(1.5) blur(12px); backdrop-filter:saturate(1.5) blur(12px); border-bottom:1px solid var(--line); }
header h1 { font-size:15.5px; font-weight:650; letter-spacing:-.2px; margin:0; }
header h1 a { display:flex; align-items:center; gap:9px; color:var(--ink); text-decoration:none; }
.brand-mark { width:28px; height:28px; border-radius:8px; background:var(--brand); color:#fff; display:inline-flex; align-items:center; justify-content:center; box-shadow:0 1px 2px rgba(15,23,42,.22); flex:none; }
.brand-mark svg { width:16px; height:16px; display:block; }
header .ver { font-size:11.5px; font-weight:500; color:var(--muted); background:#f3f5f8; border-radius:999px; padding:2px 8px; }
header .ver:empty { display:none; }
header nav { margin-left:auto; display:flex; gap:2px; }
header nav a { color:var(--muted); font-size:14px; font-weight:500; padding:6px 13px; border-radius:8px; text-decoration:none; transition:background .15s,color .15s; }
header nav a:hover { color:var(--ink); background:#f3f5f8; }
header nav a.active { color:var(--ink); background:#eef1f6; font-weight:600; }
.mcp-chip { display:inline-flex; align-items:center; gap:6px; font-size:12.5px; font-weight:500; padding:4px 11px; border-radius:999px; border:1px solid var(--line); background:#fff; color:#475467; white-space:nowrap; text-decoration:none; }
.mcp-chip::before { content:""; width:6px; height:6px; border-radius:50%; background:#c3cad6; flex:none; }
.mcp-chip:hover { border-color:var(--line-2); color:#475467; text-decoration:none; }
.mcp-chip.on { color:var(--green); border-color:#bfe3cf; background:#f4fbf7; }
.mcp-chip.on::before { background:#16a35a; box-shadow:0 0 0 3px rgba(22,163,90,.16); }

/* ---------- 版心 ---------- */
main { max-width:1080px; margin:28px auto 96px; padding:0 24px; }
main.wide { max-width:1140px; }
.page-head { display:flex; align-items:flex-end; gap:16px; flex-wrap:wrap; margin-bottom:22px; }
.page-title { font-size:var(--fs-title); font-weight:650; letter-spacing:-.4px; line-height:1.25; margin:0; }
.page-sub { font-size:15px; color:var(--muted); line-height:1.6; margin:6px 0 0; }
.head-actions { margin-left:auto; display:flex; gap:8px; flex-wrap:wrap; align-items:center; }

/* ---------- 区块：纯白块面 + 图标标题 + 细线分隔 ---------- */
section, .card { background:var(--surface); border:1px solid var(--line); border-radius:14px; padding:22px 26px 24px; margin-bottom:18px; box-shadow:var(--sh-1); overflow-x:auto; }
h2 { font-size:var(--fs-h2); font-weight:650; letter-spacing:-.15px; line-height:1.4; margin:0 0 14px; display:flex; align-items:center; gap:9px; }
.sec-ico { width:28px; height:28px; border-radius:8px; background:var(--brand-bg); color:var(--brand); display:inline-flex; align-items:center; justify-content:center; flex:none; }
.sec-ico svg { width:16px; height:16px; display:block; }
h3 { font-size:var(--fs-h3); font-weight:650; margin:16px 0 8px; color:var(--ink); }
.sec-desc { font-size:var(--fs-sub); color:var(--muted); line-height:1.65; margin:-6px 0 14px; }
section > .sec-desc { padding-left:37px; }
.sec-quiet { background:#fbfcfd; border-color:#e9ecf1; box-shadow:none; padding:20px 24px 22px; }
.sec-quiet > h2 { font-size:15.5px; color:var(--ink-2); }
.sec-quiet .sec-ico { width:26px; height:26px; border-radius:7px; background:#eef1f5; color:#6b7689; }
.sec-quiet .sec-ico svg { width:14px; height:14px; }
.meta { color:var(--muted); font-size:var(--fs-sub); line-height:1.65; margin:8px 0; }
.ok { color:var(--green); } .bad { color:var(--red); }
.empty { color:var(--muted); text-align:center; padding:16px; font-size:14px; }
.empty-card { text-align:center; padding:34px 24px; }
.empty-card h2 { justify-content:center; }

/* ---------- 按钮 ---------- */
button { display:inline-flex; align-items:center; justify-content:center; gap:6px; padding:8px 14px; border:1px solid var(--line-2); background:#fff; color:var(--ink); border-radius:var(--r-md); cursor:pointer; font-family:inherit; font-size:14.5px; font-weight:500; line-height:1.35; white-space:nowrap; transition:background .15s,border-color .15s,box-shadow .15s,color .15s; }
button:hover { background:#f6f7fa; border-color:#c2cad8; }
button:disabled { opacity:.5; cursor:default; }
button.primary { background:var(--brand); border-color:var(--brand); color:#fff; box-shadow:0 1px 2px rgba(59,91,219,.3); }
button.primary:hover { background:var(--brand-ink); border-color:var(--brand-ink); }
button.big { padding:10px 18px; font-size:15px; border-radius:10px; }
button.danger { color:var(--red); border-color:#f0c4c4; background:#fff; }
button.danger:hover { background:var(--red-bg); border-color:#e8a9a9; }
button.danger-solid { background:var(--red); color:#fff; border-color:var(--red); }
button.danger-solid:hover { background:#a82323; border-color:#a82323; }
button.mini { padding:4px 10px; font-size:13px; border-radius:7px; }
a.btn { display:inline-flex; align-items:center; gap:6px; padding:8px 14px; border:1px solid var(--line-2); background:#fff; border-radius:var(--r-md); color:var(--ink); font-size:14.5px; font-weight:500; line-height:1.35; text-decoration:none; white-space:nowrap; transition:background .15s,border-color .15s,box-shadow .15s; }
a.btn:hover { background:#f6f7fa; border-color:#c2cad8; color:var(--ink); text-decoration:none; }
a.btn.primary { background:var(--brand); border-color:var(--brand); color:#fff; box-shadow:0 1px 2px rgba(59,91,219,.3); }
a.btn.primary:hover { background:var(--brand-ink); border-color:var(--brand-ink); color:#fff; }
a.btn.big { padding:10px 18px; font-size:15px; border-radius:10px; }
a.btn-link { color:var(--brand); font-size:13.5px; padding:0 2px; }
a.btn-link:hover { text-decoration:underline; }

/* ---------- 表单 ---------- */
input[type=text], input[type=password], input[type=number], textarea, select { font-family:inherit; font-size:15px; line-height:1.5; padding:8px 11px; border:1px solid var(--line-2); border-radius:var(--r-md); background:#fff; color:var(--ink); max-width:100%; transition:border-color .15s,box-shadow .15s; }
input::placeholder, textarea::placeholder { color:#a2acbc; }
input[type=text]:focus, input[type=password]:focus, input[type=number]:focus, textarea:focus, select:focus { outline:none; border-color:var(--brand); box-shadow:0 0 0 3px rgba(59,91,219,.14); }
input[type=checkbox] { width:15px; height:15px; margin:0; }
textarea { width:100%; line-height:1.65; padding:11px 13px; }
textarea[readonly] { background:var(--well); color:var(--ink-2); border-color:var(--line); }
label { display:inline-flex; flex-direction:column; font-size:13px; color:var(--ink-2); gap:5px; margin:0; vertical-align:top; }
label.inline { flex-direction:row; align-items:center; gap:7px; font-size:13.5px; }
section > label { margin-bottom:10px; }
.row { display:flex; flex-wrap:wrap; align-items:flex-end; gap:10px 12px; margin-bottom:12px; }
.row:last-child { margin-bottom:0; }
.row > .meta { margin:0; align-self:center; }
.row-inline { display:flex; gap:8px; flex-wrap:wrap; }
.row-inline input[type=text] { flex:1; min-width:200px; }
.cfg-text { width:100%; font:12.5px/1.6 var(--mono); margin-top:6px; }

/* ---------- 徽标 / 提示 / 标签 ---------- */
.pill { display:inline-flex; align-items:center; padding:2px 10px; border-radius:999px; font-size:13px; font-weight:600; line-height:1.5; white-space:nowrap; }
.pill.red { background:var(--red-bg); color:var(--red); }
.pill.yellow { background:var(--amber-bg); color:var(--amber); }
.pill.green { background:var(--green-bg); color:var(--green); }
.pill.blue { background:var(--brand-bg); color:var(--brand-ink); }
.pill.gray { background:var(--gray-bg); color:#5b6678; }
/* 有文字的背景板一律干净：中性浅底 + 1px 细线 + 左侧色条，不上彩色底 */
.hint { background:var(--well); border:1px solid var(--line); border-left:3px solid var(--faint); border-radius:var(--r-md); padding:11px 14px; font-size:var(--fs-sub); line-height:1.65; color:var(--ink-2); margin:10px 0; }
.hint:empty { display:none; }
.hint b { color:var(--ink); font-weight:650; }
.hint.info { border-left-color:var(--brand); }
.hint.warn { border-left-color:#d99a1e; }
.hint.ok { border-left-color:var(--green); }
.hint.bad { border-left-color:var(--red); }
.tag-chip { display:inline-flex; align-items:center; gap:6px; border:1px solid var(--line); border-radius:var(--r-md); padding:3px 10px; font-size:13.5px; color:var(--ink-2); background:var(--well); margin:0 6px 6px 0; }
.tag-chip .x { border:none; background:none; padding:0 1px; color:var(--faint); cursor:pointer; font-size:12px; line-height:1; }
.tag-chip .x:hover { color:var(--red); }
.tag { font-size:11.5px; padding:1px 8px; border-radius:999px; border:1px solid var(--line-2); margin-right:4px; }
.tag.active { color:var(--green); border-color:#bfe3cf; background:var(--green-bg); }
.tag.expired { color:var(--red); border-color:#f0c4c4; background:var(--red-bg); }

/* ---------- 首页：Agent 连接面板 ---------- */
.agent-rows { display:flex; flex-direction:column; border:1px solid var(--line); border-radius:var(--r-lg); overflow:hidden; }
.agent-row { display:flex; align-items:center; gap:10px; flex-wrap:wrap; padding:12px 16px; border-bottom:1px solid var(--line); background:var(--surface); font-size:14.5px; }
.agent-row:last-child { border-bottom:none; }
.agent-name { font-weight:650; color:var(--ink); min-width:128px; }
.agent-hint { color:var(--muted); font-size:14px; }
.agent-foot { display:flex; align-items:center; gap:14px; flex-wrap:wrap; margin-top:12px; }
/* 首页顶部：Agent 连接状态条（置顶；点击打开弹框查看详情） */
.agent-strip { position:sticky; top:64px; z-index:55; display:flex; align-items:center; gap:6px 12px; flex-wrap:wrap; padding:8px 12px; margin:0 0 14px; background:rgba(255,255,255,.95); border:1px solid var(--line); border-radius:12px; box-shadow:0 2px 8px rgba(15,23,42,.05); cursor:pointer; font-size:13.5px; }
.agent-strip:hover { border-color:#c2cad8; }
.agent-strip-label { font-weight:650; color:var(--ink); white-space:nowrap; }
.agent-strip-items { display:flex; flex-wrap:wrap; gap:6px; flex:1; min-width:0; }
.ast-chip { display:inline-flex; align-items:center; gap:4px; padding:2px 9px; border-radius:999px; background:#f2f4f8; color:var(--ink-2); font-size:12.5px; font-weight:550; white-space:nowrap; }
.ast-chip.on { background:var(--green-bg); color:var(--green); }
.ast-chip.off { background:var(--gray-bg); color:#5b6678; }
.ast-chip.warn { background:var(--amber-bg); color:var(--amber); }
.agent-strip-more { color:var(--brand); font-weight:600; white-space:nowrap; }

/* ---------- 项目卡：最新结论 + 漏斗 ---------- */
.proj-latest { display:flex; align-items:center; gap:8px; margin-top:10px; font-size:15px; color:var(--ink-2); }
.proj-funnel { display:flex; gap:26px; flex-wrap:wrap; margin-top:12px; padding-top:12px; border-top:1px solid #f0f2f6; }
.fitem { font-size:14px; color:var(--muted); }
.fitem b { font-size:21px; font-weight:650; color:var(--ink); margin-right:6px; font-variant-numeric:tabular-nums; }
.fitem.good b { color:var(--green); }
.fitem small { font-size:12.5px; color:var(--muted); margin-left:4px; font-weight:500; }
.stat small { font-size:12px; color:var(--muted); font-weight:500; }
.funnel-note { font-size:12.5px; color:var(--muted); line-height:1.55; margin-top:6px; }
.deliver-tag { display:inline-flex; align-items:center; padding:1px 9px; border-radius:999px; font-size:12.5px; font-weight:600; margin-left:6px; white-space:nowrap; }
.deliver-tag.ok { background:var(--green-bg); color:var(--green); }
.deliver-tag.bad { background:var(--amber-bg); color:var(--amber); }
#p-deliver .gate-banner { margin:12px 0 0; }

/* ---------- 项目详情：监理控制台（实时） ---------- */
.ctl-grid { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:0 0 12px; }
.ctl-card { border:1px solid var(--line); border-radius:var(--r-lg); padding:14px 16px; background:var(--surface); }
.ctl-card h3 { margin:0 0 8px; font-size:13.5px; font-weight:650; color:var(--muted); letter-spacing:.02em; }
.ctl-big { font-size:15px; color:var(--ink); font-weight:550; line-height:1.6; }
.ctl-line { font-size:14.5px; color:var(--ink-2); line-height:1.75; }
.ctl-sub { font-size:13.5px; color:var(--muted); line-height:1.7; }
.live-feed { display:flex; flex-direction:column; border:1px solid var(--line); border-radius:10px; overflow:hidden; margin-top:2px; }
.live-item { display:flex; gap:10px; align-items:baseline; padding:8px 12px; border-bottom:1px solid #f1f3f7; font-size:14px; }
.live-item:last-child { border-bottom:none; }
.live-time { font-family:var(--mono); font-size:12.5px; color:var(--faint); flex:none; }
.live-src { flex:none; font-size:12px; font-weight:600; padding:1px 8px; border-radius:999px; background:#eef1f6; color:#475467; }
.live-src.mcp { background:var(--brand-bg); color:var(--brand-ink); }
.live-text { color:var(--ink-2); line-height:1.55; }
.live-empty { padding:14px; color:var(--muted); font-size:14px; }

/* ---------- 项目详情：检查内容与规则（层级树） ---------- */
.chk-group { border:1px solid var(--line); border-radius:var(--r-lg); padding:14px 16px; margin-bottom:10px; background:var(--surface); }
.chk-group:last-child { margin-bottom:0; }
.chk-head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
.chk-kind { font-size:12.5px; font-weight:650; color:var(--brand-ink); background:var(--brand-bg); border-radius:6px; padding:2px 8px; }
.chk-kind.pack { color:#475467; background:#eef1f6; }
.chk-kind.method { color:#6d28d9; background:#f1ecfe; }
.chk-name { font-size:16px; font-weight:650; color:var(--ink); }
.chk-meta { font-size:13.5px; color:var(--muted); }
.chk-detach { margin-left:auto; }
.chk-pack-name { font-size:14px; font-weight:600; color:var(--ink-2); margin:10px 0 0; }
.chk-rules { list-style:none; margin:4px 0 0; padding:0; }
.chk-rule { display:flex; gap:8px; align-items:baseline; padding:7px 0; border-top:1px solid #f3f5f8; font-size:14.5px; color:var(--ink-2); line-height:1.55; }
.chk-rule:first-child { border-top:none; }
.chk-rule .pill { flex:none; }
.chk-rule-title { flex:1; min-width:180px; }
.chk-rule-kind { flex:none; font-size:12.5px; color:var(--faint); font-family:var(--mono); max-width:46%; word-break:break-all; }
.chk-up { font-size:12.5px; color:var(--red); }

/* ---------- 分页 / 报告滚动区 ---------- */
.pager { display:flex; align-items:center; gap:12px; margin-top:12px; flex-wrap:wrap; }
.pager .meta { margin:0; }
.report-scroll { max-height:460px; overflow:auto; border:1px solid var(--line); border-radius:var(--r-lg); padding:6px 16px; margin-top:12px; background:var(--surface); }

/* ---------- 监理库：层级关系图 ---------- */
.trend-bars { display:flex; align-items:flex-end; gap:4px; height:56px; padding:4px 2px 0; margin:4px 0 10px; border-bottom:1px solid var(--line); }
.t-bar { display:inline-block; width:14px; border-radius:3px 3px 0 0; background:#c9d2e3; flex:none; }
.t-bar.green { background:#8fd3ad; }
.t-bar.yellow { background:#f0c36a; }
.t-bar.red { background:#ef8f8f; }
.lib-lead { font-size:14.5px; color:var(--ink-2); margin:0 0 10px; }
.scope-tabs { display:inline-flex; background:#eceff4; border-radius:10px; padding:3px; gap:2px; margin:2px 0 8px; }
.scope-tab { border:none; background:transparent; color:var(--muted); font-size:13.5px; font-weight:550; padding:6px 15px; border-radius:8px; box-shadow:none; }
.scope-tab:hover { background:rgba(255,255,255,.6); color:var(--ink); }
.scope-tab.on { background:#fff; color:var(--ink); font-weight:600; box-shadow:0 1px 2px rgba(15,23,42,.14), 0 0 0 1px rgba(15,23,42,.04); }
.scope-tab .cnt { font-weight:500; color:var(--faint); margin-left:5px; font-variant-numeric:tabular-nums; }
.scope-tab.on .cnt { color:var(--muted); }
.scope-note { margin:0 0 8px; }
.lib-hier { display:grid; grid-template-columns:1fr auto 1fr auto 1fr auto 1fr; align-items:stretch; gap:10px; margin-bottom:10px; }
.hier-box { border:1px solid var(--line); border-radius:var(--r-lg); padding:12px 14px; background:var(--surface); }
.hier-box .h-t { font-size:15px; font-weight:650; color:var(--ink); margin-bottom:4px; line-height:1.45; }
.hier-box .h-d { font-size:13.5px; color:var(--muted); line-height:1.6; }
.hier-box.core { border-color:var(--brand); box-shadow:0 0 0 1px var(--brand); background:#f7f9ff; }
.hier-arrow { align-self:center; color:var(--faint); font-size:12.5px; text-align:center; line-height:1.5; white-space:nowrap; }
.lib-note { font-size:13.5px; color:var(--muted); line-height:1.65; margin:0 0 16px; }
.cm-group { border:1px solid var(--line); border-radius:var(--r-md); padding:10px 12px; margin-bottom:10px; }
.cm-pack { font-size:14px; font-weight:650; color:var(--ink); margin-bottom:4px; }
.cm-row { display:flex; align-items:center; gap:10px; padding:6px 0; border-top:1px solid #f3f5f8; flex-direction:row; font-size:14.5px; cursor:pointer; }
.cm-row:first-of-type { border-top:none; }
.cm-title { flex:1; min-width:160px; color:var(--ink-2); line-height:1.5; }
.cm-src { display:block; font-family:var(--mono); font-size:12px; color:var(--faint); }
.cm-sev { flex:none; font-size:13.5px; padding:4px 8px; }
.lib-path { font-family:var(--mono); font-size:12.5px; color:var(--faint); margin-top:4px; word-break:break-all; }
.chk-note { font-size:13px; color:var(--muted); line-height:1.6; margin:4px 0 8px; }
.chk-path { font-family:var(--mono); font-size:12px; color:var(--faint); font-weight:400; word-break:break-all; margin-top:2px; }

/* ---------- 看板：项目卡 ---------- */
.proj-list { display:flex; flex-direction:column; gap:16px; }
.proj-card { background:var(--surface); border:1px solid var(--line); border-radius:14px; padding:20px 24px; cursor:pointer; box-shadow:var(--sh-1); transition:box-shadow .18s,border-color .18s; }
.proj-card:hover { border-color:var(--line-2); box-shadow:var(--sh-2); }
.proj-top { display:flex; align-items:center; gap:9px; flex-wrap:wrap; }
.dot { width:9px; height:9px; border-radius:50%; flex:none; background:#c3cad6; }
.dot.red { background:var(--red); } .dot.yellow { background:#d99a1e; } .dot.green { background:#16a35a; } .dot.unknown { background:#c3cad6; }
.proj-name { font-size:22px; font-weight:650; letter-spacing:-.2px; color:var(--ink); text-decoration:none; }
.proj-name:hover { color:var(--brand); text-decoration:none; }
.proj-path { font-family:var(--mono); font-size:13px; color:var(--faint); margin-top:3px; word-break:break-all; }
.proj-bottom { display:flex; align-items:center; gap:10px; flex-wrap:wrap; padding-top:12px; border-top:1px solid #f0f2f6; }
.proj-bound { flex:1; min-width:220px; font-size:14px; color:var(--muted); line-height:1.6; }
.proj-time { font-size:13.5px; color:var(--faint); }
.proj-actions { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-left:auto; }

/* ---------- 项目详情：指标条 / 问题卡 / 绑定 ---------- */
.stat-row { display:flex; flex-wrap:wrap; border:1px solid var(--line); border-radius:var(--r-lg); margin:12px 0; background:var(--surface); overflow:hidden; }
.stat { flex:1 1 0; min-width:96px; padding:11px 16px 10px; border-right:1px solid var(--line); display:flex; flex-direction:column; gap:1px; font-size:13.5px; color:var(--muted); }
.stat:last-child { border-right:none; }
.stat b { font-size:25px; font-weight:650; line-height:1.2; letter-spacing:-.5px; color:var(--ink); font-variant-numeric:tabular-nums; margin:0; }
.stat.red b { color:var(--red); } .stat.yellow b { color:var(--amber); } .stat.blue b { color:var(--brand); } .stat.green b { color:var(--green); } .stat.gray b { color:var(--muted); }
.finding-card { background:var(--surface); border:1px solid var(--line); border-left:3px solid var(--red); border-radius:10px; padding:14px 16px 10px; margin-bottom:10px; }
.finding-card:last-child { margin-bottom:0; }
.finding-card.sev-warn { border-left-color:#d99a1e; } .finding-card.sev-review { border-left-color:var(--brand); } .finding-card.sev-error, .finding-card.adv { border-left-color:#b6bfcc; }
.f-head { display:flex; align-items:flex-start; gap:8px; flex-wrap:wrap; }
.f-head .pill { margin-top:1px; }
.f-title { font-size:15.5px; font-weight:600; line-height:1.55; flex:1; min-width:200px; color:var(--ink); }
.f-meta { font-family:var(--mono); font-size:13px; color:var(--muted); margin:6px 0 0; word-break:break-all; }
.f-fix { font-size:14.5px; color:var(--green); margin-top:8px; line-height:1.6; }
.f-foot { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-top:10px; padding-top:10px; border-top:1px solid #f1f3f7; }
.f-rule { font-family:var(--mono); font-size:13px; color:var(--faint); margin-right:auto; }
.mount-group { margin-bottom:14px; }
.mount-label { font-size:12px; font-weight:600; letter-spacing:.03em; color:var(--faint); margin-bottom:7px; }
.picks { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
.timeline { border-left:2px solid #e8ebf1; margin-left:5px; padding-left:18px; display:flex; flex-direction:column; gap:10px; }
.tl-item { position:relative; font-size:14.5px; line-height:1.65; color:var(--ink-2); }
.tl-item::before { content:""; position:absolute; left:-24px; top:5.5px; width:8px; height:8px; border-radius:50%; background:#c3cad6; box-shadow:0 0 0 2px #fbfcfd; }
.tl-item.registered::before, .tl-item.resumed::before { background:#16a35a; }
.tl-item.paused::before { background:#98a2b3; } .tl-item.check::before { background:var(--brand); } .tl-item.gate::before { background:var(--violet); } .tl-item.waive::before, .tl-item.signoff::before { background:#d99a1e; }
.tl-time { font-family:var(--mono); color:var(--faint); font-size:12.5px; margin-right:8px; }
.gate-banner { background:var(--surface); border:1px solid var(--line); border-left:4px solid; border-radius:var(--r-lg); padding:16px 20px; margin:14px 0 0; }
.gate-banner.ok { border-left-color:var(--green); }
.gate-banner.bad { border-left-color:var(--red); }
.gate-banner .g-title { font-size:20px; font-weight:700; letter-spacing:-.2px; }
.gate-banner.ok .g-title { color:var(--green); }
.gate-banner.bad .g-title { color:var(--red); }
.gate-banner > div { font-size:14.5px; color:var(--ink-2); margin-top:2px; }
.gate-banner ul { margin:8px 0 0; padding-left:20px; font-size:14.5px; line-height:1.7; color:var(--ink-2); }

/* ---------- 监理库 ---------- */
.tabs { display:inline-flex; background:#eceff4; border-radius:10px; padding:3px; gap:2px; margin:0 0 16px; }
.tab-btn { border:none; background:transparent; color:var(--muted); font-size:14px; font-weight:550; padding:7px 19px; border-radius:8px; box-shadow:none; }
.tab-btn:hover { background:rgba(255,255,255,.6); color:var(--ink); }
.tab-btn.on { background:#fff; color:var(--ink); font-weight:600; box-shadow:0 1px 2px rgba(15,23,42,.14), 0 0 0 1px rgba(15,23,42,.04); }
.tab-panel[hidden] { display:none; }
/* 概念说明：纯白底 + 细线，只有示例条带一点靛蓝竖线 */
.tab-explain { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); padding:18px 20px; margin-bottom:16px; color:var(--ink-2); font-size:var(--fs-sub); line-height:1.7; }
.tab-explain > b { display:block; font-size:15px; font-weight:650; color:var(--ink); margin-bottom:5px; }
.tab-explain b { color:var(--ink); font-weight:600; }
.tab-explain .ex { background:var(--well); border:1px solid var(--line); border-left:3px solid var(--brand); border-radius:var(--r-md); padding:10px 13px; margin-top:10px; font-size:14px; line-height:1.65; color:var(--ink-2); }
.tab-explain .meta { color:var(--muted); margin:10px 0 0; line-height:1.65; }
.tab-explain .meta b { color:var(--ink-2); }
.dropzone { border:1.5px dashed #c6cfdd; border-radius:var(--r-lg); padding:26px 18px; text-align:center; color:var(--ink-2); background:var(--well); cursor:pointer; font-size:14.5px; font-weight:550; transition:border-color .15s,background .15s; }
.dropzone:hover, .dropzone.over { border-color:var(--brand); background:#f5f8ff; color:var(--brand-ink); }
.dropzone small { display:block; margin-top:4px; font-size:12.5px; color:var(--muted); font-weight:400; }
.lib-list { display:flex; flex-direction:column; gap:10px; }
.lib-row { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); padding:16px 18px; display:flex; gap:16px; flex-wrap:wrap; align-items:flex-start; }
.lib-main { flex:1; min-width:240px; }
.lib-name { font-size:16.5px; font-weight:650; color:var(--ink); line-height:1.5; }
.lib-desc { font-size:var(--fs-sub); color:var(--ink-2); line-height:1.6; margin:4px 0 6px; }
.lib-meta { font-size:13.5px; color:var(--muted); display:flex; gap:4px 12px; flex-wrap:wrap; align-items:center; line-height:1.7; }
.lib-actions { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
.lib-bound { font-size:12.5px; color:var(--ink-2); margin-top:10px; display:flex; gap:2px 6px; flex-wrap:wrap; align-items:center; }
.pk-name { font-weight:600; font-size:14.5px; color:var(--ink); }
.pk-meta { font-size:13px; color:var(--muted); font-weight:400; }
.pk-desc { font-size:13.5px; color:var(--muted); margin-top:3px; line-height:1.55; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }
.pick-list { display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:10px; }
.pick-card { display:flex; gap:10px; align-items:flex-start; flex-direction:row; border:1px solid var(--line); border-radius:10px; padding:12px 14px; cursor:pointer; background:var(--surface); font-size:14px; transition:border-color .15s,background .15s; }
.pick-card:hover { border-color:var(--line-2); }
.pick-card.on { border-color:var(--brand); background:#f7f9ff; box-shadow:inset 0 0 0 1px var(--brand); }
.pick-card input { margin-top:3px; }
.rule-card { background:var(--surface); border:1px solid var(--line); border-left:3px solid var(--red); border-radius:10px; padding:14px 16px; margin-bottom:10px; }
.rule-card.sev-warn { border-left-color:#d99a1e; } .rule-card.sev-review { border-left-color:var(--brand); } .rule-card.sev-gray { border-left-color:#c3cad6; }
.rule-card .rc-head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; font-size:14.5px; font-weight:600; line-height:1.5; color:var(--ink); }
.rule-card .rc-line { font-size:13.5px; color:var(--ink-2); margin-top:5px; line-height:1.6; }
.rule-card .rc-fix { font-size:13.5px; color:var(--green); margin-top:8px; line-height:1.6; }
details.tech { margin-top:8px; font-size:12.5px; color:var(--muted); }
details.tech summary { cursor:pointer; }
details.tech summary:hover { color:var(--ink-2); }
details.tech pre { margin:8px 0 0; }
details.waivers { margin-top:8px; font-size:13.5px; color:var(--ink-2); }
details.waivers summary { cursor:pointer; }
.waiver-row { padding:5px 0; font-size:12.5px; line-height:1.65; color:var(--ink-2); }

/* ---------- 弹框 ---------- */
.modal { position:fixed; inset:0; background:rgba(15,23,42,.45); -webkit-backdrop-filter:blur(4px); backdrop-filter:blur(4px); display:flex; align-items:center; justify-content:center; z-index:99; padding:18px; }
.modal[hidden] { display:none; }
.modal-box { background:var(--surface); border-radius:var(--r-xl); box-shadow:var(--sh-pop); width:min(680px,100%); max-height:88vh; display:flex; flex-direction:column; padding:24px 26px; gap:12px; overflow:auto; }
.modal-box.wide { width:min(880px,100%); }
.modal-box.confirm { width:min(480px,100%); }
.modal-box h2 { display:block; font-size:18px; margin:0 0 2px; }
.modal-box h3 { font-size:14.5px; margin:12px 0 8px; }
.confirm-title { font-size:18px !important; margin:0 !important; }
.confirm-lines { margin:4px 0 6px; padding-left:18px; font-size:14px; line-height:1.7; color:var(--ink-2); }
.confirm-actions { display:flex; gap:10px; justify-content:flex-end; margin-top:6px; }
.fs-list { border:1px solid var(--line); border-radius:10px; overflow:auto; flex:1; min-height:200px; }
.fs-item { padding:10px 12px; border-bottom:1px solid #f1f3f7; cursor:pointer; display:flex; gap:8px; align-items:center; font-size:14px; }
.fs-item:hover { background:var(--well); }
.fs-item .proj { margin-left:auto; font-size:11.5px; color:var(--green); background:var(--green-bg); padding:1px 8px; border-radius:999px; }

/* ---------- 自动监理说明块（.ai-box 不再有底色，两块白卡） ---------- */
.ai-box { display:flex; flex-direction:column; gap:12px; margin-top:12px; }
.steps { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; }
.step { border:1px solid var(--line); border-radius:var(--r-lg); padding:16px 18px; background:var(--surface); display:flex; flex-direction:column; gap:8px; text-align:left; }
.step .t { font-weight:650; font-size:14.5px; color:var(--ink); }
.step .d { font-size:var(--fs-sub); color:var(--muted); flex:1; line-height:1.6; }
.guide-actions { display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin-top:16px; justify-content:center; }

/* ---------- 报告 / 表格 ---------- */
.md-body { font-size:14px; line-height:1.7; }
.md-body h1 { font-size:17px; margin:14px 0 6px; }
.md-body h2 { display:block; font-size:15.5px; margin:16px 0 6px; }
.md-body h3 { font-size:14px; margin:12px 0 4px; }
.md-body table { margin:8px 0; border-collapse:collapse; width:100%; }
.md-body th { font-size:13px; color:var(--muted); font-weight:600; text-align:left; padding:7px 10px; border-bottom:1px solid var(--line); background:var(--well); }
.md-body td { border-bottom:1px solid #f1f3f7; padding:7px 10px; text-align:left; font-size:14px; }
.md-body ul { margin:4px 0; padding-left:20px; }
.md-body p { margin:5px 0; }
.md-body li.md-sub { list-style:none; margin-left:-14px; color:var(--ink-2); font-size:13px; }
table.simple { border-collapse:collapse; width:100%; font-size:14.5px; }
table.simple th { text-align:left; font-size:13px; font-weight:600; color:var(--muted); padding:7px 10px; border-bottom:1px solid var(--line); white-space:nowrap; }
table.simple td { padding:8px 10px; border-bottom:1px solid #f1f3f7; vertical-align:top; }
section .card { padding:14px 16px; margin-bottom:10px; border-radius:var(--r-lg); box-shadow:none; }

/* ---------- 项目页头部微调 ---------- */
#p-time { margin-left:auto; }
#auto-line .pill, #auto-status-line .pill, #env-line .pill { margin-right:4px; }
#results-sec > .row:first-child { margin-bottom:6px; }

/* ---------- 响应式 ---------- */
@media (max-width:720px) {
  header { height:auto; min-height:52px; padding:8px 14px; flex-wrap:wrap; }
  main { padding:0 14px; margin-top:20px; }
  section, .card { padding:18px 16px; }
  section > .sec-desc { padding-left:0; }
  .lib-hier { grid-template-columns:1fr; }
  .hier-arrow { padding:2px 0; }
  .ctl-grid { grid-template-columns:1fr; }
  .proj-card { padding:16px; }
  .proj-name { font-size:18px; }
  .fitem b { font-size:19px; }
  .proj-funnel { gap:18px; }
  .proj-actions { width:100%; }
  .proj-actions > * { flex:1; text-align:center; }
  .page-title { font-size:22px; }
  .stat-row { display:grid; grid-template-columns:repeat(2,1fr); }
  .stat { border-right:none; border-bottom:1px solid var(--line); }
  .stat:nth-child(odd) { border-right:1px solid var(--line); }
  .modal { padding:0; align-items:flex-end; }
  .modal-box { border-radius:16px 16px 0 0; width:100%; max-height:92vh; }
}
"""

NAV = (
    '<nav><a href="/" class="{home}">看板</a><a href="/rulepacks" class="{packs}">监理库</a>'
    '<a href="/insights" class="{insights}">洞察</a>'
    '<a href="/settings" class="{settings}">设置</a></nav>'
)

COMMON_JS = """
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
async function api(method, url, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  const res = await fetch(url, opts);
  let data = null;
  try { data = await res.json(); } catch (e) { data = { ok: false, error: "响应不是 JSON" }; }
  if (!res.ok && data && data.ok === undefined) data.ok = false;
  return data;
}
async function fileToB64(file) {
  return await new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1]);
    r.onerror = () => reject(r.error);
    r.readAsDataURL(file);
  });
}
function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return String(iso);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function statusLabel(st) { return ({green: "通过", yellow: "有提醒", red: "有拦截", unknown: "未检查"})[st] || st; }

const FUNNEL_NOTE = "指标说明：检查次数：累计执行检查的次数，文件修改后自动检查；自动监理未运行时可在详情页使用备用按钮重新检查；发现问题：历次检查中出现过的不重复问题数量（按规则与文件去重）；已解决：曾经出现、现已不再出现的问题数量。「可交付」为自动结论：最新代码检查通过、无未豁免拦截项、人工确认项均已签核时自动显示，无需手动操作。";
function verdictLine(p) {
  if (!p.summary) return { cls: "unknown", text: "尚未执行检查：保持看板运行将自动检查" };
  const s = p.summary;
  const parts = [];
  if (s.block) parts.push(s.block + " 条拦截项（必须修复）");
  if (s.warn) parts.push(s.warn + " 条提醒");
  if (s.review) parts.push(s.review + " 条人工确认项");
  if (s.pass) parts.push(s.pass + " 条规则通过");
  if (s.waived) parts.push(s.waived + " 条已豁免");
  if (s.error) parts.push(s.error + " 条检查出错");
  return { cls: p.status || "unknown", text: "最新检查：" + (parts.join(" · ") || "无可检查的规则") };
}
function funnelStatsHtml(st) {
  st = st || {};
  return `<span class="stat"><b>${st.checks || 0}</b>检查次数</span>
    <span class="stat"><b>${st.issues_found || 0}</b>发现问题</span>
    <span class="stat green"><b>${st.issues_resolved || 0}</b>已解决</span>`;
}
const DELIVER_REASON_TEXT = {
  no_report: "尚未执行检查",
  report_stale: "文件已变更，正在自动重新检查",
  stale_stamp: "上次通过后文件有变更，正在自动重新检查",
  block_findings: "存在未修复的拦截项",
  unsigned_review: "存在未确认的人工确认项",
  no_rules: "未绑定检查内容",
  missing_dir: "项目目录不存在",
  config_error: "项目配置读取失败",
};
function deliverReasonsText(d) {
  const out = [];
  for (const r of ((d && d.reasons) || [])) {
    const t = DELIVER_REASON_TEXT[r.code] || r.message || r.code;
    if (t && !out.includes(t)) out.push(t);
  }
  return out.join("；") || "不可交付";
}

// 写操作审批（面板确认）：AI 通过 MCP 发起的写操作会先挂起；页面每 2.5 秒轮询一次待审批列表，所有页面均显示确认条。
async function loadApprovals() {
  let el = document.getElementById("approval-bar");
  if (!el) {
    el = document.createElement("div");
    el.id = "approval-bar";
    el.style.cssText = "position:sticky;top:0;z-index:70;max-width:1180px;margin:0 auto;padding:8px 16px 0;";
    document.body.insertBefore(el, document.body.firstChild);
  }
  const d = await api("GET", "/api/v1/approvals");
  const rows = (d && d.approvals) || [];
  el.classList.toggle("has-apr", Boolean(rows.length || APR_MSG));
  el.hidden = !(rows.length || APR_MSG);
  if (!rows.length) {
    el.innerHTML = APR_MSG ? `<div class="hint ${APR_MSG.cls}" style="margin:0 0 8px">${esc(APR_MSG.text)}</div>` : "";
    return;
  }
  el.innerHTML = rows.map(a => `<div class="hint warn" data-apr="${esc(a.id)}" style="margin:0 0 8px;display:flex;gap:12px;align-items:center;flex-wrap:wrap;box-shadow:0 6px 18px rgba(0,0,0,.12)">
    <div style="flex:1;min-width:260px"><b>AI 请求修改监理配置（待批准，点击允许后立即执行）</b>
      <div style="margin-top:3px">${esc(a.summary || a.tool)}</div>
      <div class="meta" style="margin:3px 0 0">${esc(a.tool)} · ${esc(a.id)} · 约 ${Math.max(1, Math.round((a.seconds_left || 0) / 60))} 分钟内有效，逾期自动失效</div>
      ${a.legacy ? '<div class="meta" style="margin:3px 0 0">该请求由旧版本 AI 连接创建：点击「允许」后需在对应 AI 对话中回复“继续”让它重试；也可拒绝后让 AI 在新会话里重新发起</div>' : ''}</div>
    <div style="display:flex;gap:6px;flex-shrink:0">
      <button class="primary apr-allow" data-id="${esc(a.id)}">允许</button>
      <button class="apr-deny" data-id="${esc(a.id)}">拒绝</button>
    </div>
  </div>`).join("");
  el.querySelectorAll(".apr-allow").forEach(b => b.onclick = () => decideApproval(b.dataset.id, "allow"));
  el.querySelectorAll(".apr-deny").forEach(b => b.onclick = () => decideApproval(b.dataset.id, "deny"));
}
let APR_MSG = null;
function aprFlash(cls, text) {
  APR_MSG = { cls, text };
  setTimeout(() => { APR_MSG = null; loadApprovals(); }, 8000);
}
async function decideApproval(id, action) {
  const res = await api("POST", "/api/v1/approvals/" + encodeURIComponent(id), { action });
  if (!res || !res.ok) {
    aprFlash("bad", "处理失败：" + ((res && res.error) || "未知错误"));
    await loadApprovals();
    return;
  }
  if (action === "allow") {
    const r = res.result || {};
    if (res.result_ok) aprFlash("ok", "已允许并执行：" + (r.name || r.project || "操作已完成") + "（AI 下次查询状态即可看到结果）");
    else aprFlash("bad", "已允许，但执行未成功：" + (r.error || "未知原因"));
  } else {
    aprFlash("info", "已拒绝该请求，不会执行。");
  }
  await loadApprovals();
  if (action === "allow" && typeof load === "function") { try { load(); } catch (e) {} }
}
setTimeout(loadApprovals, 300);
setInterval(() => { if (!document.hidden) loadApprovals(); }, 2500);
function sevLabel(sev, advisory, status) {
  if (status === "error") return "检查出错";
  if (advisory) return "仅参考";
  return ({block: "拦截", warn: "提醒", review: "人工确认"})[sev] || "提醒";
}
function sevCls(sev, advisory, status) {
  if (status === "error" || advisory) return "gray";
  return sev === "block" ? "red" : (sev === "warn" ? "yellow" : (sev === "review" ? "blue" : "gray"));
}
function fmtGlobs(g) {
  const arr = Array.isArray(g) ? g : [g];
  return arr.map(x => {
    const s = String(x);
    if (s === "**/*") return "所有文件";
    let m = s.match(/^\\*\\*\\/\\*\\.(\\w+)$/); if (m) return `任意目录的 .${m[1]} 文件`;
    m = s.match(/^([\\w./-]+)\\/\\*\\.(\\w+)$/); if (m) return `${m[1]} 目录下的 .${m[2]} 文件`;
    return `路径形如 ${s} 的文件`;
  }).join("、");
}
function describeWhen(when) {
  if (!when || (!when.include && !when.exclude)) return "项目内全部文件";
  const parts = [];
  if (when.include) parts.push("仅检查 " + fmtGlobs(when.include));
  if (when.exclude) parts.push("排除 " + fmtGlobs(when.exclude));
  return parts.join("；");
}
function describeCheck(r) {
  const kind = r.kind || "builtin";
  const c = r.check || {};
  if (kind === "command") return `运行命令：${(c.cmd || []).join(" ")}（在项目根目录执行，退出码 0 为通过）`;
  if (kind === "script") return `运行规则包自带脚本：${c.entry || "（未指定）"}（需信任）`;
  if (kind === "llm") return `AI 审阅：按评分要点给出建议（级别为「仅参考」，不会拦截）：${String(c.rubric || "").split("\\n")[0].slice(0, 60)}`;
  if (kind === "prompt") return `提示词规则（非检查项）：为 AI 编写的指引，需要时随简报提供给 Agent：${String(c.prompt || r.message || "").slice(0, 60)}`;
  switch (c.type || "") {
    case "naming": return `文件名（不含扩展名）必须完全符合格式 ${c.pattern}`;
    case "forbidden_regex": return `文件内容中出现 ${c.pattern} 即判为不合格`;
    case "exists": return `必须存在：${(c.paths || []).join("、")}`;
    case "file_size": return c.max_kb != null ? `每个文件不得超过 ${c.max_kb} KB` : `每个文件不得超过 ${c.max_bytes} 字节`;
    case "png_size": {
      const a = [];
      if (c.max_width != null) a.push(`宽度不超过 ${c.max_width}`);
      if (c.max_height != null) a.push(`高度不超过 ${c.max_height}`);
      if (c.min_width != null) a.push(`宽度不小于 ${c.min_width}`);
      if (c.min_height != null) a.push(`高度不小于 ${c.min_height}`);
      if (c.must_be_power_of_two) a.push("宽高必须是 2 的幂（如 64、128）");
      return "PNG 图片尺寸：" + (a.join("、") || "按配置限制");
    }
    case "png_palette": return `图片颜色数不超过 ${c.max_colors || "?"} 种` + (c.allowed_colors ? `，且仅可使用色板文件 ${c.allowed_colors} 中的颜色` : "");
    case "glob_count": {
      const inc = fmtGlobs(c.include);
      if (c.min != null && c.max != null) return `「${inc}」的文件数量须在 ${c.min}–${c.max} 个之间`;
      if (c.min != null) return `「${inc}」的文件至少 ${c.min} 个`;
      if (c.max != null) return `「${inc}」的文件最多 ${c.max} 个`;
      return `「${inc}」的文件数量按配置限制`;
    }
    case "json_schema": return `按 ${c.schema_file || "规则内置格式"} 校验匹配的 JSON 文件`;
    case "manifest_refs": return `读取清单文件 ${c.manifest} 中「${(c.fields || []).join("、")}」列出的每一项，对应文件必须存在`;
    case "text_contains": return `文件内容中必须出现 ${c.pattern}，且不少于 ${c.min_count || 1} 次`;
    case "asset_refs": return `代码中引用的素材名必须均存在于 ${c.asset_dir} 目录`;
    default: return `自定义检查（${c.type || kind}）：细节见下方「技术细节」`;
  }
}
async function initHeader() {
  try {
    const h = await api("GET", "/api/v1/health");
    const ver = document.getElementById("ver");
    if (ver) ver.textContent = "v" + (h.version || "");
    const chip = document.getElementById("mcp-chip");
    if (chip) {
      const m = h.mcp || {};
      if (m.connected) { chip.textContent = "AI 助手对话：已接通"; chip.className = "mcp-chip on"; }
      else if (m.last_seen) { chip.textContent = "AI 助手对话：已配置，近期无调用"; chip.className = "mcp-chip"; }
      else { chip.textContent = "AI 助手对话：未配置"; chip.className = "mcp-chip"; }
      chip.title = m.last_seen ? ("上次 AI 调用：" + m.last_seen + " · " + (m.last_method || "")) : "需在「设置」页面复制 MCP 配置并粘贴到 AI 客户端，AI 助手方可调用本平台";
    }
    return h;
  } catch (e) { return {}; }
}
setInterval(() => { initHeader(); }, 20000);

const SEC_ICON_PAT = {
  alert:'<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  shield:'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  bolt:'<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>',
  layers:'<path d="m12 2 10 5-10 5L2 7l10-5z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
  file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  list:'<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/>',
  bookmark:'<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/>',
  importi:'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
  package:'<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
  book:'<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>',
  sliders:'<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M2 14h4"/><path d="M10 8h4"/><path d="M18 16h4"/>',
  plug:'<path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8z"/>',
  cpu:'<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3"/><path d="M15 1v3"/><path d="M9 20v3"/><path d="M15 20v3"/><path d="M20 9h3"/><path d="M20 14h3"/><path d="M1 9h3"/><path d="M1 14h3"/>',
  spark:'<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3z"/>',
  database:'<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/><path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3"/>',
  chart:'<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
  clock:'<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  trend:'<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
  folder:'<path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2z"/>',
  compass:'<circle cx="12" cy="12" r="10"/><path d="m16.2 7.8-2.9 6.3-6.3 2.9 2.9-6.3 6.3-2.9z"/>',
  ring:'<circle cx="12" cy="12" r="9"/>'
};
const SEC_ICON_MAP = [
  ["当前问题", "alert"], ["发布前验收", "shield"], ["自动监理", "bolt"],
  ["检查内容与规则", "layers"], ["用了哪些检查", "layers"], ["Agent 连接", "plug"],
  ["历史报告", "file"], ["监理日志", "list"], ["处理记录", "bookmark"],
  ["导入规则包", "importi"], ["已导入的规则包", "package"], ["导入方法论", "importi"], ["已导入的方法论", "book"],
  ["已有的策略", "sliders"], ["AI 助手接入", "plug"], ["运行环境", "cpu"], ["AI 模型", "spark"],
  ["数据位置", "database"], ["快速上手", "compass"], ["选择本地项目文件夹", "folder"],
  ["选择检查内容", "layers"], ["项目总览", "chart"], ["到期提醒", "clock"], ["全局高频规则", "trend"]
];
function decorateSections() {
  const svg = (p) => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">' + p + "</svg>";
  document.querySelectorAll("section").forEach(sec => {
    const h2 = sec.querySelector("h2");
    if (!h2 || h2.dataset.secIco) return;
    h2.dataset.secIco = "1";
    const txt = h2.textContent || "";
    const hit = SEC_ICON_MAP.find(([k]) => txt.includes(k));
    const span = document.createElement("span");
    span.className = "sec-ico";
    span.innerHTML = svg(SEC_ICON_PAT[hit ? hit[1] : "ring"]);
    h2.insertBefore(span, h2.firstChild);
  });
}
decorateSections();
function uiConfirm(opts) {
  return new Promise((resolve) => {
    let m = document.getElementById("ui-confirm");
    if (!m) { m = document.createElement("div"); m.id = "ui-confirm"; m.className = "modal"; document.body.appendChild(m); }
    m.hidden = false;
    m.innerHTML = `<div class="modal-box confirm"><h2 class="confirm-title">${esc(opts.title || "操作确认")}</h2>
      <ul class="confirm-lines">${(opts.lines || []).map(l => `<li>${esc(l)}</li>`).join("")}</ul>
      <div class="confirm-actions"><button id="uc-cancel" class="big">取消</button><button id="uc-ok" class="big ${opts.danger ? "danger-solid" : "primary"}">${esc(opts.okText || "确定")}</button></div></div>`;
    const done = (v) => { m.hidden = true; resolve(v); };
    m.querySelector("#uc-cancel").onclick = () => done(false);
    m.querySelector("#uc-ok").onclick = () => done(true);
    m.onclick = (e) => { if (e.target === m) done(false); };
    m.querySelector("#uc-cancel").focus();
  });
}
// 钩子平台选择：列出本机检测到的 AI 平台；用户手动安装时默认全选，可取消不需要的平台。
// opts: {action:"install"|"uninstall", project:"<id>"|null, okText?}
function hookAgentPicker(opts) {
  return new Promise(async (resolve) => {
    const a = await api("GET", "/api/v1/auto");
    const hk = (a && a.hooks) || {};
    const labels = hk.labels || {};
    const detected = hk.detected || [];
    const projects = hk.projects || {};
    const installed = {};
    for (const pid of Object.keys(projects)) {
      for (const ag of Object.keys(projects[pid] || {})) {
        if (projects[pid][ag] && projects[pid][ag].installed) (installed[ag] = installed[ag] || []).push(pid);
      }
    }
    const hasOn = (ag) => { const l = installed[ag] || []; return opts.project ? l.includes(opts.project) : l.length > 0; };
    const install = opts.action === "install";
    let agents = (detected.length ? detected : ["qoder"]).slice();
    if (!install) agents = agents.filter(hasOn);
    if (!agents.length) { resolve({ agents: [], cancelled: false }); return; }
    let m = document.getElementById("hook-pick-modal");
    if (!m) { m = document.createElement("div"); m.id = "hook-pick-modal"; m.className = "modal"; document.body.appendChild(m); }
    const title = opts.title || (install ? (opts.project ? "为 AI 安装自动检查钩子" : "为所有项目安装 Agent 钩子") : (opts.project ? "删除 Agent 钩子" : "删除已安装的 Agent 钩子"));
    const hint = opts.hint || (install
      ? "已默认勾选本机检测到的全部平台；取消勾选不需要的平台后安装。安装后 AI 每次修改文件都会自动检查。"
      : "勾选要删除钩子的平台；仅删除写入的钩子配置，不影响平台其他设置。");
    const rows = agents.map(ag => {
      const on = hasOn(ag);
      const checked = true;
      return `<label style="display:flex;gap:10px;align-items:center;padding:9px 12px;border:1px solid var(--line);border-radius:10px;margin-bottom:6px;background:var(--surface)">
        <input type="checkbox" class="hp-ag" value="${esc(ag)}" ${checked ? "checked" : ""}>
        <span>${esc(labels[ag] || ag)}</span>
        <span class="meta" style="margin-left:auto">${on ? "已安装" : "未安装"}</span></label>`;
    }).join("");
    m.hidden = false;
    m.innerHTML = `<div class="modal-box confirm" style="width:min(520px,100%)">
      <h2>${esc(title)}</h2>
      <div class="meta" style="margin:0">${esc(hint)}</div>
      <div id="hp-rows">${rows}</div>
      <div id="hp-msg" class="hint bad" style="display:none;margin:0"></div>
      <div class="confirm-actions"><button id="hp-cancel" class="big">取消</button><button id="hp-ok" class="big ${install ? "primary" : "danger-solid"}">${esc(opts.okText || (install ? "安装" : "删除"))}</button></div>
    </div>`;
    const close = (v) => { m.hidden = true; resolve(v); };
    m.querySelector("#hp-cancel").onclick = () => close(null);
    m.onclick = (e) => { if (e.target === m) close(null); };
    m.querySelector("#hp-ok").onclick = () => {
      const picked = Array.from(m.querySelectorAll(".hp-ag:checked")).map(x => x.value);
      if (!picked.length) { const msg = m.querySelector("#hp-msg"); msg.style.display = "block"; msg.textContent = "请至少勾选一个平台"; return; }
      close({ agents: picked, cancelled: false });
    };
  });
}
"""


_LOGO_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M12 3l7 3v5.2c0 4.4-3 7.9-7 9.8-4-1.9-7-5.4-7-9.8V6l7-3z"/>'
    '<path d="M9 12.2l2.1 2.1 4-4.1"/></svg>'
)


def _header(active):
    return (
        '<header><h1><a href="/"><span class="brand-mark">' + _LOGO_SVG + '</span>Project Supervision</a></h1><span class="ver" id="ver"></span>'
        + NAV.format(
            home='class="active"' if active == "home" else "",
            packs='class="active"' if active == "packs" else "",
            insights='class="active"' if active == "insights" else "",
            settings='class="active"' if active == "settings" else "",
        )
        + '<a class="mcp-chip" id="mcp-chip" href="/settings#sec-mcp">AI 助手对话</a></header>'
    ).replace('class=""', "")


INDEX_HTML = (
    """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%233b5bdb'/%3E%3Cpath d='M7 12.5l3 3 7-7' fill='none' stroke='%23fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<title>Project Supervision — 我的项目</title>
<style>"""
    + STYLE
    + """</style>
</head>
<body>
"""
    + _header("home")
    + """
<main class="wide">
  <div class="page-head">
    <div>
      <h1 class="page-title">我的项目</h1>
      <p class="page-sub" id="summary-line">AI 每次修改文件后自动触发监理检查，无需手动操作；查看结果、确认与放行均在页面完成。</p>
    </div>
    <div class="head-actions">
      <a class="btn primary big" href="/register" id="new-project-btn">＋ 登记新项目</a>
    </div>
  </div>

  <div id="agent-strip" class="agent-strip" role="button" tabindex="0" title="点击查看 Agent 连接详情并安装">
    <span class="agent-strip-label">Agent 连接</span>
    <span id="agent-strip-items" class="agent-strip-items"><span class="meta" style="margin:0">正在检查</span></span>
    <span class="agent-strip-more">查看详情</span>
  </div>

  <div id="env-banner"></div>
  <div id="guide"></div>

  <div id="list" class="proj-list"></div>
  <div class="meta">点击项目卡片进入详情页：查看自动「可交付」结论、当前问题、控制台与日志。<br>
  也可通过 AI 助手完成登记、检查与修复：<a href="/settings#sec-mcp">在「设置」页面复制 MCP 配置并粘贴到 AI 客户端</a>。</div>
</main>

<div class="modal" id="agent-modal" hidden>
  <div class="modal-box wide" id="agent-panel">
    <div class="row" style="align-items:center;margin-bottom:0">
      <h2 style="margin:0">Agent 连接</h2>
      <button id="agent-modal-close" style="margin-left:auto">关闭</button>
    </div>
    <div class="sec-desc" style="margin:0">本平台与 AI 编程工具之间有两条连接：<b>① 自动监理钩子</b>：AI 每次修改文件后自动检查，拦截问题直接回传给 AI 修复，安装后无需其他操作；<b>② AI 助手对话（MCP）</b>：在 AI 对话框中提出「检查该项目」，AI 即通过该通道调用本平台，首次使用需先在「设置」页面粘贴一段配置。</div>
    <div id="agent-rows" class="agent-rows"><div class="agent-row"><span class="agent-hint">正在检查</span></div></div>
    <div class="agent-foot">
      <span class="meta" id="live-ind" style="margin:0">文件监听：检测中</span>
      <a class="btn-link" href="/settings#sec-auto">前往「设置 → 自动监理」安装或查看说明</a>
    </div>
  </div>
</div>
<script>
"""
    + COMMON_JS
    + """
const AGENT_LABELS = { qoder: "Qoder CN", claude: "Claude Code", workbuddy: "WorkBuddy", trae: "Trae", codex: "Codex" };

function renderGuide(projects) {
  const g = document.getElementById("guide");
  if (projects.length) { g.innerHTML = ""; return; }
  g.innerHTML = `<section class="empty-card">
    <h2>快速上手（三步）</h2>
    <div class="steps">
      <div class="step"><div class="t">1 · 登记项目</div><div class="d">选择本地项目文件夹完成登记，检查内容可在登记后绑定。</div></div>
      <div class="step"><div class="t">2 · 自动检查（无需手动操作）</div><div class="d">AI 每次修改文件后自动触发检查；拦截问题直接回传给 AI 修复，未修复完成前不会结束任务。</div></div>
      <div class="step"><div class="t">3 · 可交付自动判定</div><div class="d">检查通过、拦截项清零、人工确认项完成签核后，页面自动显示「✓ 可交付」，无需手动操作。</div></div>
    </div>
    <div class="guide-actions" style="justify-content:center;margin-top:16px">
      <a class="btn primary big" href="/register">＋ 登记首个项目</a>
      <button class="big" id="demo-btn">生成示例项目</button>
      <span class="meta" id="demo-msg" style="margin:0"></span>
    </div>
  </section>`;
  decorateSections();
  const db = document.getElementById("demo-btn");
  if (db) db.onclick = async () => {
    const dm = document.getElementById("demo-msg");
    db.disabled = true; if (dm) { dm.className = "meta"; dm.textContent = "正在生成示例"; }
    const r = await api("POST", "/api/v1/demo", {});
    if (!r.ok) { if (dm) { dm.className = "hint bad"; dm.textContent = "示例生成失败：" + (r.error || "未知错误"); } db.disabled = false; return; }
    await load(); loadAgentPanel();
  };
}

async function loadAgentPanel() {
  const el = document.getElementById("agent-rows");
  if (!el) return;
  const [a, h] = await Promise.all([api("GET", "/api/v1/auto"), api("GET", "/api/v1/health")]);
  const hk = (a && a.hooks) || {};
  const labels = hk.labels || AGENT_LABELS;
  const detected = hk.detected || [];
  const glob = hk.global || {};
  const proj = hk.projects || {};
  const rows = [];
  const chips = [];
  const agents = detected.length ? detected : Object.keys(AGENT_LABELS);
  for (const ag of agents) {
    const name = labels[ag] || AGENT_LABELS[ag] || ag;
    const gOn = !!(glob[ag] && glob[ag].installed);
    let onCount = 0, total = 0;
    for (const pid of Object.keys(proj)) { total++; if (proj[pid] && proj[pid][ag] && proj[pid][ag].installed) onCount++; }
    const missing = Object.keys(proj).filter(pid => !(proj[pid] && proj[pid][ag] && proj[pid][ag].installed));
    const partial = onCount > 0 && onCount < total;
    let pill, hint;
    if (gOn) { pill = '<span class="pill green">自动监理钩子：已安装（全局）</span>'; hint = "AI 每次修改文件后自动检查，拦截问题回传给 AI 修复"; }
    else if (onCount > 0 && !partial) {
      pill = `<span class="pill green">自动监理钩子：已安装（全部 ${total} 个项目）</span>`;
      hint = "AI 每次修改文件后自动检查，拦截问题回传给 AI 修复";
    }
    else if (onCount > 0) {
      pill = `<span class="pill yellow">自动监理钩子：部分项目已安装（${onCount}/${total}）</span>`;
      hint = "AI 每次修改文件后自动检查，拦截问题回传给 AI 修复" + (missing.length ? `；未安装的项目：${missing.join("、")}` : "");
    }
    else { pill = '<span class="pill gray">自动监理钩子：未安装</span>'; hint = "未安装；可在「设置 → 自动监理」或项目详情页勾选要安装的平台（默认 Qoder CN）"; }
    if (!detected.length) hint = "未检测到已安装的 AI 编程工具，默认按 Qoder CN 处理";
    rows.push(`<div class="agent-row"><span class="agent-name">${esc(name)}</span>${pill}<span class="agent-hint">${esc(hint)}</span></div>`);
    if (gOn || onCount > 0) {
      const agState = gOn ? "钩子已安装（全局）" : (partial ? `钩子已安装 ${onCount}/${total}` : `钩子已安装（${onCount} 个项目）`);
      const chipTitle = !gOn && missing.length ? `未安装的项目：${missing.join("、")}` : "";
      chips.push(`<span class="ast-chip on"${chipTitle ? ` title="${esc(chipTitle)}"` : ""}>${esc(name)} · ${esc(agState)}</span>`);
    }
  }
  if (!chips.length) chips.push('<span class="ast-chip off" title="尚未为任何 AI 平台安装自动检查钩子">AI 钩子 · 未安装</span>');
  const m = (h && h.mcp) || {};
  const tool = (m.last_method || "").replace("tools/call:", "");
  if (m.connected) {
    rows.push(`<div class="agent-row"><span class="agent-name">AI 助手对话（MCP）</span><span class="pill green">已接通</span><span class="agent-hint">最近活动 ${esc(fmtTime(m.last_seen))}${tool ? " · AI 最近调用的平台工具：" + esc(tool) : ""}</span></div>`);
    chips.push('<span class="ast-chip on">AI 助手对话（MCP） · 已接通</span>');
  } else if (m.last_seen) {
    rows.push(`<div class="agent-row"><span class="agent-name">AI 助手对话（MCP）</span><span class="pill gray">已配置，近期无调用</span><span class="agent-hint">上次活动 ${esc(fmtTime(m.last_seen))}${tool ? " · " + esc(tool) : ""}${m.count ? "（累计 " + esc(String(m.count)) + " 次）" : ""}。仅当 AI 在对话框中调用平台工具时才有记录；超过 5 分钟无调用即显示本状态，下次调用后自动变为「已接通」，无需处理</span></div>`);
    chips.push('<span class="ast-chip warn">AI 助手对话（MCP） · 已配置，近期无调用</span>');
  } else {
    rows.push(`<div class="agent-row"><span class="agent-name">AI 助手对话（MCP）</span><span class="pill gray">未配置</span><span class="agent-hint">尚未配置：在「设置 → AI 助手接入」复制配置并粘贴到 AI 客户端一次，之后即可在对话框中通过 AI 完成登记、检查与修复</span></div>`);
    chips.push('<span class="ast-chip off">AI 助手对话（MCP） · 未配置</span>');
  }
  el.innerHTML = rows.join("");
  const ind = document.getElementById("live-ind");
  const w = (a && a.watch) || {};
  if (w.alive) {
    ind.textContent = "文件监听：运行中（文件修改后约 " + Math.max(2, Math.ceil(Number(w.debounce || 0) + 2)) + " 秒内自动重新检查）";
    ind.className = "meta ok";
    chips.push('<span class="ast-chip on">文件监听 · 运行中</span>');
  } else {
    ind.textContent = "文件监听：未运行（运行 supervision start 启动看板后即可自动监听文件）";
    ind.className = "meta";
    chips.push('<span class="ast-chip off">文件监听 · 未运行</span>');
  }
  const strip = document.getElementById("agent-strip-items");
  if (strip) strip.innerHTML = chips.join("");
}


async function load() {
  loadEnvBanner();
  const data = await api("GET", "/api/v1/projects");
  const projects = data.projects || [];
  renderGuide(projects);
  const list = document.getElementById("list");
  if (!projects.length) { list.innerHTML = ""; return; }
  list.innerHTML = projects.map(p => {
    const v = verdictLine(p);
    const mounts = [];
    if ((p.rulepacks || []).length) mounts.push("规则包 " + p.rulepacks.map(esc).join("、"));
    if ((p.methodologies || []).length) mounts.push("方法论 " + p.methodologies.map(esc).join("、"));
    const bound = mounts.length ? "已绑定检查内容：" + mounts.join(" · ") : "尚未绑定检查内容，进入项目详情后可绑定";
    const st = p.stats || {};
    const dl = p.deliverable || {};
    const dTag = dl.ok
      ? '<span class="deliver-tag ok" title="自动判定：最新代码检查通过、无未豁免拦截项、人工确认项均已签核">✓ 可交付</span>'
      : `<span class="deliver-tag bad" title="自动判定：${esc(deliverReasonsText(dl))}">✗ 不可交付</span>`;
    const supPill = p.paused ? '<span class="pill gray">已暂停监理</span>' : '<span class="pill green">监理中</span>';
    const noHook = !!(p.hooks && !p.hooks.installed && !p.paused);
    const hookPill = noHook ? '<span class="pill yellow" title="该项目尚未安装「自动检查钩子」：AI 写入或修改文件时不会自动触发检查，拦截问题也不会回传；进入项目详情页可一键安装">AI 钩子未安装</span>' : "";
    return `<div class="proj-card" data-card="${esc(p.id)}" role="link" tabindex="0">
      <div class="proj-top">
        <a class="proj-name" href="/project/${encodeURIComponent(p.id)}">${esc(p.name)}</a>
        ${supPill}
        ${hookPill}
        ${p.checking ? '<span class="pill blue">正在检查</span>' : ""}
        <span class="proj-time" style="margin-left:auto">${p.generated_at ? "最近检查 " + esc(fmtTime(p.generated_at)) : "尚未检查"}</span>
      </div>
      <div class="proj-path">${esc(p.path)}</div>
      <div class="proj-latest"><span class="dot ${esc(v.cls)}"></span><span>${esc(v.text)}</span>${dTag}</div>
      <div class="proj-funnel">
        <span class="fitem" title="累计执行检查的次数：文件修改后自动检查；自动监理未运行时可在详情页使用备用按钮重新检查"><b>${st.checks || 0}</b>检查次数</span>
        <span class="fitem" title="历次检查中出现过的不重复问题（按规则与文件去重）"><b>${st.issues_found || 0}</b>发现问题</span>
        <span class="fitem good" title="曾经出现、现已不再出现的问题"><b>${st.issues_resolved || 0}</b>已解决</span>
      </div>
      <div class="funnel-note">${FUNNEL_NOTE}</div>
      <div class="proj-bottom">
        <span class="proj-bound">${bound}</span>
        <div class="proj-actions">
          <a class="btn primary" href="/project/${encodeURIComponent(p.id)}">进入项目</a>
        </div>
      </div>
    </div>`;
  }).join("");
  list.querySelectorAll(".proj-card").forEach(card => {
    card.onclick = (e) => { if (e.target.closest("button,a")) return; location.href = "/project/" + encodeURIComponent(card.dataset.card); };
    card.onkeydown = (e) => { if (e.key === "Enter") location.href = "/project/" + encodeURIComponent(card.dataset.card); };
  });
}
initHeader().then(h => {
  if (h.watch) {
    const es = new EventSource("/api/v1/events");
    let timer = null;
    es.addEventListener("update", () => { if (timer) return; timer = setTimeout(() => { timer = null; load(); }, 200); });
  }
});
async function loadEnvBanner() {
  const el = document.getElementById("env-banner");
  if (!el) return;
  const d = await api("GET", "/api/v1/env");
  if (!d || !d.ok || !(d.missing || []).length) { el.innerHTML = ""; return; }
  const rows = d.missing.map(m => {
    const who = (m.needed_by || []).map(n => `${n.kind}《${n.id}》`).slice(0, 2).join("、");
    const inst = m.install || {};
    const act = inst.can_auto
      ? `<button class="env-install" data-tool="${esc(m.tool)}">一键安装 ${esc(m.tool)}</button>`
      : `手动安装：<code>${esc(inst.command || "")}</code>`;
    return `<div style="margin:4px 0">✗ <b>${esc(m.tool)}</b>（${esc(who)} 需要）　${act}</div>`;
  }).join("");
  el.innerHTML = `<div class="hint warn" id="env-banner-box" style="margin:0 0 12px"><b>运行环境缺少 ${d.missing.length} 项</b>：依赖这些工具的检查程序将无法执行。${rows}<div class="meta" style="margin:4px 0 0"><span id="env-banner-msg"></span><a href="/settings#sec-env">前往「设置 → 运行环境」查看全部并重新检查</a></div></div>`;
  document.querySelectorAll("#env-banner .env-install").forEach(b => b.onclick = async () => {
    const msg = document.getElementById("env-banner-msg");
    b.disabled = true; b.textContent = "正在安装";
    msg.textContent = `正在安装 ${b.dataset.tool}，通常需要 1-2 分钟。`;
    const r = await api("POST", "/api/v1/env/install", { tool: b.dataset.tool });
    const res = ((r && r.results) || [])[0] || {};
    if (res.ok) { msg.textContent = "安装完成，正在重新检查。"; await new Promise(x => setTimeout(x, 500)); await loadEnvBanner(); }
    else { b.disabled = false; b.textContent = "一键安装 " + b.dataset.tool; msg.className = "bad"; msg.textContent = `自动安装失败：${res.error || ""}，可手动执行 ${res.command || ""}`; }
  });
}
const AGENT_STRIP = document.getElementById("agent-strip");
const AGENT_MODAL = document.getElementById("agent-modal");
if (AGENT_STRIP) {
  AGENT_STRIP.onclick = () => { if (AGENT_MODAL) { AGENT_MODAL.hidden = false; loadAgentPanel(); } };
  AGENT_STRIP.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); AGENT_STRIP.onclick(); } };
}
const AGENT_CLOSE = document.getElementById("agent-modal-close");
if (AGENT_CLOSE) AGENT_CLOSE.onclick = () => { if (AGENT_MODAL) AGENT_MODAL.hidden = true; };
if (AGENT_MODAL) AGENT_MODAL.onclick = (e) => { if (e.target === AGENT_MODAL) AGENT_MODAL.hidden = true; };
loadAgentPanel();
setInterval(() => { if (!document.hidden) loadAgentPanel(); }, 15000);
load();
</script>
</body>
</html>
"""
)


REGISTER_HTML = (
    """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%233b5bdb'/%3E%3Cpath d='M7 12.5l3 3 7-7' fill='none' stroke='%23fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<title>Project Supervision — 登记新项目</title>
<style>"""
    + STYLE
    + """</style>
</head>
<body>
"""
    + _header("home")
    + """
<main>
  <div class="page-head">
    <div>
      <a class="meta" href="/">← 返回看板</a>
      <h1 class="page-title">登记新项目</h1>
      <p class="page-sub">选择本地项目文件夹进行登记。登记后自动执行检查，并可一并安装 AI 自动检查钩子：AI 每次修改文件后自动被检查。</p>
    </div>
  </div>

  <section>
    <h2>步骤 1 · 选择本地项目文件夹</h2>
    <div class="row">
      <label style="flex:1;min-width:280px">项目文件夹
        <span class="row-inline">
          <input type="text" id="add-path" placeholder="点击「选择文件夹」，或直接粘贴路径">
          <button type="button" id="pick-btn" class="big primary">选择文件夹</button>
        </span>
      </label>
      <label>显示名（可选）<input type="text" id="add-name" style="width:190px" placeholder="例如：我的游戏"></label>
    </div>
    <label class="inline"><input type="checkbox" id="add-detect" checked> 自动识别素材、文档、源码文件夹；仅在项目内写入一份配置文件 .supervision/project.json</label>
    <label class="inline"><input type="checkbox" id="add-hooks" checked> 为 AI 安装自动检查钩子（推荐）：登记完成后弹出平台选择，本机检测到的平台默认全选，可自行勾选；AI 每次修改文件后自动检查，拦截问题直接回传给 AI 修复，未修复完成前不会结束；只写入项目本地钩子配置，不修改项目其他文件</label>
  </section>

  <section>
    <h2>步骤 2 · 选择检查内容（可跳过，登记后可绑定）</h2>
    <div class="tab-explain"><b>规则包：一组检查规则，绑定到项目的唯一单位；方法论：可导入的检查知识来源，导入后产出规则包与检查程序。</b>所选内容在登记后进入项目详情页绑定。<strong>无法确定时可以先留空。</strong></div>
    <div id="pick-list" class="pick-list"><span class="meta">正在加载</span></div>
  </section>

  <div class="row">
    <button class="primary big" id="add-btn">登记项目</button>
    <span id="add-msg"></span>
  </div>

  <div class="modal" id="fs-modal" hidden>
    <div class="modal-box">
      <h2 style="margin:0">选择项目文件夹</h2>
      <div class="meta" id="fs-path" style="margin:0"></div>
      <div class="fs-list" id="fs-list"></div>
      <div class="row">
        <button id="fs-up">↑ 上一级</button>
        <button class="primary big" id="fs-choose">选择此文件夹</button>
        <button id="fs-close" style="margin-left:auto">取消</button>
      </div>
    </div>
  </div>
</main>
<script>
"""
    + COMMON_JS
    + """
const fsState = { path: "", parent: null };
async function loadFs(path) {
  const data = await api("GET", "/api/v1/fs" + (path ? "?path=" + encodeURIComponent(path) : ""));
  const listEl = document.getElementById("fs-list");
  if (!data.ok) { listEl.innerHTML = `<div class="empty">${esc(data.error || "读取失败")}</div>`; return; }
  fsState.path = data.path; fsState.parent = data.parent;
  document.getElementById("fs-path").textContent = data.path;
  document.getElementById("fs-up").disabled = !data.parent;
  listEl.innerHTML = (data.dirs || []).map(d => `<div class="fs-item" data-path="${esc(d.path)}">${esc(d.name)}${d.is_project ? `<span class="proj">疑似项目</span>` : ""}</div>`).join("") || `<div class="empty">该文件夹内无子文件夹，可直接选择</div>`;
  listEl.querySelectorAll(".fs-item").forEach(it => it.onclick = () => loadFs(it.dataset.path));
}
function openFs(path) {
  document.getElementById("fs-modal").hidden = false;
  loadFs(path || "");
}
document.getElementById("pick-btn").onclick = () => openFs(document.getElementById("add-path").value.trim());
document.getElementById("fs-close").onclick = () => { document.getElementById("fs-modal").hidden = true; };
document.getElementById("fs-up").onclick = () => { if (fsState.parent) loadFs(fsState.parent); };
document.getElementById("fs-choose").onclick = () => {
  if (!fsState.path) return;
  document.getElementById("add-path").value = fsState.path;
  document.getElementById("fs-modal").hidden = true;
  const m = document.getElementById("add-msg"); m.className = "hint ok"; m.textContent = "已选择文件夹：" + fsState.path;
};

async function loadPicks() {
  const [rpD, mD] = await Promise.all([api("GET", "/api/v1/rulepacks"), api("GET", "/api/v1/methodologies")]);
  const allPacks = (rpD.packs || []).filter(p => !String(p.author || "").startsWith("methodology:"));
  const allMeths = mD.methodologies || [];
  const packs = allPacks.filter(p => p.scope !== "project");
  const meths = allMeths.filter(m => m.scope !== "project");
  const hidden = (allPacks.length - packs.length) + (allMeths.length - meths.length);
  const cards = [];
  for (const p of packs) {
    cards.push(`<label class="pick-card"><input type="checkbox" data-kind="rulepack" value="${esc(p.id)}">
      <span><span class="pk-name">${esc(p.name || p.id)}</span> <span class="pk-meta">规则包 · ${p.rule_count} 条规则</span>
      <div class="pk-desc">${esc(p.description || "（该规则包未提供说明）")}</div></span></label>`);
  }
  for (const m of meths) {
    const bindable = (m.rulepacks || []).length > 0;
    cards.push(`<label class="pick-card"><input type="checkbox" data-kind="methodology" value="${esc(m.id)}" ${bindable ? "" : "disabled"}>
      <span><span class="pk-name">${esc(m.name || m.id)}</span> <span class="pk-meta">方法论 · 自动检查：${m.program_count} 个检查程序 · 文字要求：${m.gate_count} 条门禁、${m.redline_count || 0} 条红线${bindable ? "" : " · 只有清单，不能绑定"}</span>
      <div class="pk-desc">${esc(m.description || "（未提供说明）")}</div></span></label>`);
  }
  if (hidden) cards.push(`<div class="meta" style="margin:2px 0 0">另有 ${hidden} 个<b>项目级</b>内容仅属于特定项目，不在此列出；如登记的项目即为其所属项目，登记后可在项目详情页「绑定检查内容」中绑定。</div>`);
  document.getElementById("pick-list").innerHTML = cards.join("") || `<div class="hint info" style="margin:0">监理库暂无可绑定的检查内容；登记后可前往「监理库」导入，或通过 AI 助手完成配置。</div>`;
  document.querySelectorAll("#pick-list input").forEach(cb => cb.onchange = () => cb.closest(".pick-card").classList.toggle("on", cb.checked));
}

document.getElementById("add-btn").onclick = async () => {
  const msg = document.getElementById("add-msg");
  const path = document.getElementById("add-path").value.trim();
  if (!path) { msg.className = "hint warn"; msg.textContent = "请先选择项目文件夹：点击「选择文件夹」，或粘贴路径。"; return; }
  msg.className = "hint info"; msg.textContent = "正在登记";
  const rps = [...document.querySelectorAll('#pick-list input[data-kind="rulepack"]:checked')].map(x => x.value);
  const mids = [...document.querySelectorAll('#pick-list input[data-kind="methodology"]:checked')].map(x => x.value);
  const detect = document.getElementById("add-detect").checked;
  const data = await api("POST", "/api/v1/projects", {
    path: path,
    name: document.getElementById("add-name").value.trim() || undefined,
    rulepacks: rps.length ? rps : undefined,
    detect: detect,
  });
  if (!data.ok) { msg.className = "hint bad"; msg.textContent = "登记失败：" + (data.error || JSON.stringify(data.errors || data)); return; }
  const pid = data.project.id;
  if (document.getElementById("add-hooks").checked) {
    const picked = await hookAgentPicker({ action: "install", project: pid, okText: "安装" });
    if (picked && picked.agents.length) {
      await api("POST", "/api/v1/agent-hooks", { action: "install", project: pid, scope: "project", agents: picked.agents });
    }
  }
  const fails = [];
  for (const mid of mids) {
    const r = await api("POST", `/api/v1/projects/${encodeURIComponent(pid)}/methodologies`, { add: [mid] });
    if (!r.ok) fails.push(`${mid}：${r.error || "绑定失败"}`);
  }
  if (rps.length || mids.length) await api("POST", `/api/v1/projects/${encodeURIComponent(pid)}/check`, {});
  if (fails.length) {
    msg.className = "hint warn";
    msg.textContent = "项目已登记，部分内容绑定失败，可在项目详情页重试：" + fails.join("；");
    setTimeout(() => { location.href = "/project/" + encodeURIComponent(pid); }, 1800);
  } else {
    location.href = "/project/" + encodeURIComponent(pid);
  }
};

initHeader();
loadPicks();
</script>
</body>
</html>
"""
)


PROJECT_HTML = (
    """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%233b5bdb'/%3E%3Cpath d='M7 12.5l3 3 7-7' fill='none' stroke='%23fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<title>Project Supervision — 项目详情</title>
<style>"""
    + STYLE
    + """</style>
</head>
<body>
"""
    + _header("home")
    + """
<main>
  <div class="page-head">
    <div>
      <a class="meta" href="/">← 我的项目</a>
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
        <h1 class="page-title" id="p-title">正在加载</h1>
        <span class="pill gray" id="p-sup-pill">—</span>
        <span class="pill blue" id="p-checking-pill" hidden>正在检查</span>
      </div>
      <div class="meta" id="p-path"></div>
    </div>
    <div class="head-actions">
      <button id="btn-pause" title="总开关：暂停后看板不再监听该项目文件、AI 钩子不再拦截、查询状态时也不再自动补检；可随时点击「启动监理」恢复">暂停监理</button>
      <button id="btn-check-fallback" hidden title="备用按钮：仅在未暂停且看板未监听文件时显示；看板与钩子正常运行时无需使用">重新检查</button>
      <button class="danger" id="btn-remove">删除登记</button>
    </div>
  </div>
  <div id="p-missing" class="empty" hidden>未找到该项目，请<a href="/">返回「我的项目」</a>。</div>
  <div id="p-msg"></div>
  <div id="hook-warn"></div>

  <div id="p-body">
    <section id="progress-sec">
      <div class="row" style="align-items:center;margin-bottom:4px">
        <h2 style="margin:0">监理进度</h2>
        <span class="meta" style="margin:0">与首页卡片为同一组累计数据，自动更新</span>
      </div>
      <div class="sec-desc">展示最新检查结论、自动「可交付」判定与累计指标，与首页卡片一致；下方「当前问题」为最近一次检查的快照。内容全部自动更新，无需手动操作。</div>
      <div id="p-verdict" class="proj-latest" style="margin-top:6px"></div>
      <div id="p-deliver"></div>
      <div id="p-funnel" class="stat-row"></div>
      <div class="funnel-note" id="p-funnel-note"></div>
    </section>

    <section id="results-sec">
      <div class="row" style="align-items:center;margin-bottom:4px">
        <h2 style="margin:0">当前问题</h2>
        <span class="meta" id="p-time" style="margin:0"></span>
      </div>
      <div class="sec-desc">最近一次检查发现的全部问题：优先处理「拦截」项，其次处理「提醒」与「人工确认」项；每条问题均附修复方法。</div>
      <div id="p-counts" class="stat-row"></div>
      <div id="p-lanes" class="meta"></div>
      <div id="findings"></div>
    </section>

    <section id="trend-sec">
      <h2>趋势与规则排行</h2>
      <p class="sec-desc">最近检查的趋势：每条柱对应一次检查，颜色对应拦截、提醒状态；下方为历次报告中最常命中的规则，命中次数越多越应优先修复。</p>
      <div id="trend-bars" class="trend-bars"></div>
      <div id="top-rules" class="meta"></div>
    </section>

    <section id="live-sec">
      <div class="row" style="align-items:center">
        <h2 style="margin:0">自动监理控制台</h2>
        <button id="btn-hook" style="margin-left:auto">为 AI 安装自动检查钩子</button>
      </div>
      <div class="sec-desc">AI 每次修改文件后自动触发检查，无需手动操作。此处显示当前检查状态、上次检查方式、已执行的检查程序，以及 AI 助手通过 MCP 发起的调用。</div>
      <div class="meta" id="auto-line" style="margin:0 0 12px">正在检查</div>
      <div class="ctl-grid">
        <div class="ctl-card"><h3>最近一次检查</h3><div id="ctl-last" class="ctl-line">正在加载</div></div>
        <div class="ctl-card"><h3>本次检查执行内容</h3><div id="ctl-progs" class="ctl-line">正在加载</div></div>
      </div>
      <div class="ctl-card" style="margin-bottom:12px"><h3>最近动态（检查 · 发布前验收 · AI 助手 MCP 调用）</h3><div id="live-feed" class="live-feed"><div class="live-empty">正在加载</div></div></div>
      <div class="meta" id="auto-diff" style="margin:0 0 8px">「暂停监理」：暂停整个项目的自动监理，即右上角总开关；「删除 Agent 钩子」：仅删除 AI 侧的自动检查与拦截钩子配置，停止 AI 侧自动检查；看板文件监听不受影响。</div>
      <div id="auto-msg"></div>
    </section>

    <section id="checks-sec">
      <div class="row" style="align-items:center">
        <h2 style="margin:0">检查内容与规则</h2>
        <button class="primary" id="btn-bind" style="margin-left:auto">＋ 绑定检查内容</button>
      </div>
      <p class="sec-desc">所有绑定的规则包与方法论叠加生效，同一规则包不会重复检查；绑定方法论时一并绑定其生成的规则包。以下按层级列出当前生效的每一条规则。</p>
      <div id="checks-tree"><span class="meta">正在加载</span></div>
    </section>

    <section id="reports-sec" class="sec-quiet">
      <h2>历史报告</h2>
      <div class="row">
        <label id="lane-wrap" hidden>检查通道<select id="lane-sel"></select></label>
        <label>选择检查记录<select id="hist-sel" class="hist"></select></label>
        <button class="primary btn-report" id="btn-report">查看报告</button>
      </div>
      <div class="md-body report-scroll" id="report-body" hidden></div>
    </section>

    <section id="journal-sec" class="sec-quiet">
      <h2>监理日志</h2>
      <div id="journal" class="timeline"><span class="meta">正在加载</span></div>
      <div id="j-pager" class="pager"></div>
    </section>

    <section id="records-sec" class="sec-quiet">
      <h2>处理记录</h2>
      <div class="meta">豁免：该条问题不再提示，适用于拦截与提醒，可设期限或长期，可随时点击「恢复检查」取消；删除：该条检查不再出现于问题列表，不计入已豁免，可在下方「已删除的检查项」中点击「恢复」重新启用；督促 AI 修复：登记后 AI 在下次查询状态或写文件钩子触发时必须处理该条；人工确认：表示已人工复核该「人工确认」项并认可。</div>
      <details class="waivers"><summary>豁免记录<span id="w-count">0</span> 条</summary><div id="w-list"></div></details>
      <details class="waivers"><summary>已删除的检查项<span id="m-count">0</span> 条</summary><div id="m-list"></div></details>
      <details class="waivers"><summary>人工确认记录<span id="s-count">0</span> 条</summary><div id="s-list"></div></details>
    </section>
  </div>

  <div class="modal" id="waive-modal" hidden>
    <div class="modal-box">
      <h2 style="margin:0">豁免这条问题</h2>
      <div class="meta" id="waive-target" style="margin:0"></div>
      <div class="hint info" style="margin:0">豁免后该条问题不再提示，拦截与提醒均适用；可设期限或长期有效，可随时在下方记录中点击「恢复检查」取消。</div>
      <label>原因（可留空）<input type="text" id="waive-reason" placeholder="例如：历史素材，下批统一重命名（留空表示手动忽略）"></label>
      <div class="row">
        <label>有效期限
          <select id="waive-term">
            <option value="forever">长期有效（直至恢复检查）</option>
            <option value="14">14 天</option>
            <option value="30">30 天</option>
            <option value="custom">自定义日期</option>
          </select>
        </label>
        <label id="waive-expires-wrap" hidden>到期日期<input type="text" id="waive-expires" style="width:140px" placeholder="2027-01-15"></label>
        <label>负责人<input type="text" id="waive-owner" style="width:110px" value="我"></label>
      </div>
      <div class="row"><button class="primary big" id="waive-save">豁免</button><button id="waive-cancel">取消</button><span id="waive-msg"></span></div>
    </div>
  </div>

  <div class="modal" id="sign-modal" hidden>
    <div class="modal-box">
      <h2 style="margin:0">人工确认这条问题</h2>
      <div class="meta" id="sign-target" style="margin:0"></div>
      <div class="hint info" style="margin:0">确认表示本人已复核并认可该条问题。启用发布前验收的人工确认要求后，仅已签核的「人工确认」项才会放行。</div>
      <label>确认理由（必填）<input type="text" id="sign-reason" placeholder="例如：已人工复核，符合要求"></label>
      <div class="row">
        <label>确认人<input type="text" id="sign-owner" style="width:110px" value="我"></label>
        <label>有效期（留空表示长期）<input type="text" id="sign-expires" style="width:140px" placeholder="2027-01-15"></label>
      </div>
      <div class="row"><button class="primary big" id="sign-save">确认</button><button id="sign-cancel">取消</button><span id="sign-msg"></span></div>
    </div>
  </div>

  <div class="modal" id="bind-modal" hidden>
    <div class="modal-box wide">
      <div class="row" style="align-items:center"><h2 style="margin:0">绑定检查内容</h2><button id="bind-close" style="margin-left:auto">关闭</button></div>
      <div class="hint info" style="margin:0"><b>选择方式：</b>可绑定多个规则包，全部生效；同一规则出现在多个规则包时按最严格级别计算（拦截 &gt; 人工确认 &gt; 提醒），不重复计数。绑定方法论即绑定其生成的规则包并接入检查程序。取消勾选并保存即解绑，不会修改项目内文件。</div>
      <div id="bind-pick"></div>
      <div class="row"><button class="primary big" id="bind-save">保存绑定</button><span id="bind-msg"></span></div>
    </div>
  </div>
</main>
<script>
"""
    + COMMON_JS
    + """
const PID = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
let CUR = null;
let WAIVE_CTX = null, SIGN_CTX = null;
let J_PAGE = 1; const J_SIZE = 10; let J_TOTAL = 0;
let CUR_PACKS = {}, STRATS = [], METHS = [], CHECKS_READY = false;
let LIVE_LAST_CHECK = null; let LIVE_READY = false;
let PENDING_NUDGES = new Set();

function mdInline(s) {
  return s.replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\\*\\*([^*]+)\\*\\*/g, "<b>$1</b>");
}
function mdToHtml(text) {
  const lines = String(text).split("\\n");
  let html = "";
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const t = line.trim();
    if (!t) { i++; continue; }
    if (t.startsWith("|") && i + 1 < lines.length && /^\\s*\\|[\\s:|-]+\\|\\s*$/.test(lines[i + 1])) {
      const cells = t.split("|").slice(1, -1).map(c => c.trim());
      html += "<table><thead><tr>" + cells.map(c => "<th>" + mdInline(esc(c)) + "</th>").join("") + "</tr></thead><tbody>";
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const row = lines[i].trim().split("|").slice(1, -1).map(c => c.trim());
        html += "<tr>" + row.map(c => "<td>" + mdInline(esc(c)) + "</td>").join("") + "</tr>";
        i++;
      }
      html += "</tbody></table>";
      continue;
    }
    const h = t.match(/^(#{1,3})\\s+(.*)$/);
    if (h) { const lv = h[1].length; html += `<h${lv}>${mdInline(esc(h[2]))}</h${lv}>`; i++; continue; }
    if (/^\\s*[-*]\\s+/.test(line)) {
      html += "<ul>";
      while (i < lines.length && /^\\s*[-*]\\s+/.test(lines[i])) {
        const nested = /^\\s{2,}/.test(lines[i]);
        const content = lines[i].replace(/^\\s*[-*]\\s+/, "");
        html += `<li class="${nested ? "md-sub" : ""}">${mdInline(esc(content))}</li>`;
        i++;
      }
      html += "</ul>";
      continue;
    }
    html += `<p>${mdInline(esc(t))}</p>`;
    i++;
  }
  return html;
}

function findingCard(f) {
  const sev = f.status === "error" ? "error" : f.severity;
  const label = sevLabel(sev, f.advisory, f.status);
  const cls = sevCls(sev, f.advisory, f.status);
  const file = f.file ? `${esc(f.file)}${f.line ? ":" + f.line : ""}` : "整个项目";
  let actions = "";
  if (f.status !== "error" && !f.advisory) {
    if (f.signed) actions = `<span class="pill green">已确认</span> `;
    else if (sev === "review") actions += `<button class="mini f-confirm" data-rule="${esc(f.rule_id)}" data-file="${esc(f.file || "")}">人工确认</button> `;
    const nk = `${f.rule_id}|${f.file || ""}`;
    if (PENDING_NUDGES.has(nk)) actions += `<span class="pill blue" title="已登记督促：AI 下次查询状态或写文件钩子触发时必须先修复该条">已督促 AI</span> `;
    else actions += `<button class="mini f-nudge" data-rule="${esc(f.rule_id)}" data-file="${esc(f.file || "")}" data-msg="${esc(f.message || "")}" data-fix="${esc(f.fix || "")}" title="登记督促项：AI 下次查询状态或写文件钩子触发时，必须按修复方法处理该条">督促 AI 修复</button> `;
    if (sev !== "review") actions += `<button class="mini f-waive" data-rule="${esc(f.rule_id)}" data-file="${esc(f.file || "")}">豁免</button> `;
    actions += `<button class="mini f-mute" data-rule="${esc(f.rule_id)}" data-file="${esc(f.file || "")}" title="彻底删除该条检查项，不修改代码与规则，可在下方「已删除的检查项」中恢复">删除</button>`;
  }
  return `<div class="finding-card sev-${esc(sev)}${f.advisory ? " adv" : ""}">
    <div class="f-head"><span class="pill ${cls}">${esc(label)}</span><span class="f-title">${esc(f.message || f.rule_id)}</span></div>
    <div class="f-meta">${file}</div>
    ${f.fix ? `<div class="f-fix">修复方法：${esc(f.fix)}</div>` : ""}
    <div class="f-foot"><span class="f-rule">规则编号 ${esc(f.rule_id)}</span>${actions}</div>
  </div>`;
}
function chip(kind, id, label) {
  return `<span class="tag-chip">${esc(label || id)}<button class="x chip-x" data-kind="${esc(kind)}" data-id="${esc(id)}" title="解绑">✕</button></span>`;
}

async function loadJournal(page) {
  if (page == null) page = J_PAGE;
  const j = await api("GET", `/api/v1/projects/${encodeURIComponent(PID)}/journal?limit=${J_SIZE}&offset=${Math.max(0, (page - 1) * J_SIZE)}`);
  const el = document.getElementById("journal");
  const items = j.entries || [];
  J_TOTAL = Number(j.total || 0);
  const pages = Math.max(1, Math.ceil(J_TOTAL / J_SIZE));
  if (page > pages) return loadJournal(pages);
  J_PAGE = page;
  el.innerHTML = items.length ? items.map(e => `<div class="tl-item ${esc(e.kind || "")}"><span class="tl-time">${esc(fmtTime(e.ts))}</span>${esc(e.text)}</div>`).join("") : `<span class="meta">暂无日志记录。</span>`;
  const pager = document.getElementById("j-pager");
  if (!pager) return;
  if (pages <= 1) { pager.innerHTML = `<span class="meta">共 ${J_TOTAL} 条日志</span>`; return; }
  pager.innerHTML = `<button class="mini" id="j-prev" ${page <= 1 ? "disabled" : ""}>‹ 上一页</button><span class="meta">第 ${page} / ${pages} 页 · 共 ${J_TOTAL} 条</span><button class="mini" id="j-next" ${page >= pages ? "disabled" : ""}>下一页 ›</button>`;
  const pv = document.getElementById("j-prev"), nx = document.getElementById("j-next");
  if (pv) pv.onclick = () => loadJournal(J_PAGE - 1);
  if (nx) nx.onclick = () => loadJournal(J_PAGE + 1);
}

async function loadHistory() {
  const laneSel = document.getElementById("lane-sel");
  const wrap = document.getElementById("lane-wrap");
  if (CUR && (CUR.lanes || []).length > 1) {
    wrap.hidden = false;
    const cur = laneSel.value;
    laneSel.innerHTML = CUR.lanes.map(l => `<option value="${esc(l.lane)}">${esc(l.lane)} · ${esc(statusLabel(l.status))}</option>`).join("");
    if (cur) laneSel.value = cur;
  }
  const lane = laneSel && !wrap.hidden && laneSel.value && laneSel.value !== "default" ? laneSel.value : "";
  const q = lane ? "?lane=" + encodeURIComponent(lane) : "";
  const data = await api("GET", `/api/v1/projects/${encodeURIComponent(PID)}/reports` + q);
  const reports = data.reports || [];
  const hist = document.getElementById("hist-sel");
  hist.innerHTML = reports.map(r => `<option value="${esc(r.name)}">${esc(fmtTime(r.generated_at) || r.name)} · ${esc(statusLabel(r.status || ""))}</option>`).join("") || `<option value="">（暂无报告）</option>`;
}
async function toggleReport() {
  const body = document.getElementById("report-body");
  if (!body.hidden) { body.hidden = true; return; }
  const laneSel = document.getElementById("lane-sel");
  const wrap = document.getElementById("lane-wrap");
  const lane = laneSel && !wrap.hidden && laneSel.value && laneSel.value !== "default" ? laneSel.value : "";
  const ts = document.getElementById("hist-sel").value;
  const params = [];
  if (ts) params.push("ts=" + encodeURIComponent(ts));
  if (lane) params.push("lane=" + encodeURIComponent(lane));
  const qs = params.length ? "?" + params.join("&") : "";
  const res = await fetch(`/api/v1/projects/${encodeURIComponent(PID)}/report.md` + qs);
  body.hidden = false;
  body.innerHTML = res.ok ? mdToHtml(await res.text()) : `<p class="bad">暂无报告：请先执行检查。</p>`;
}

function triggerLabel(t) {
  return ({ manual: "手动检查", watch: "看板文件监听", hook: "Agent 钩子（AI 修改文件）", status: "AI 查询状态", mcp: "AI 助手（MCP）" }[t] || "手动检查");
}
function shortStatus(st) { return ({ red: "有拦截", yellow: "有提醒", green: "通过", unknown: "未检查" }[st] || st || ""); }

function packRulesHtml(pid, overrides, showName) {
  const pk = CUR_PACKS[pid] || { name: pid, rules: [] };
  const rules = pk.rules || [];
  const lis = rules.map(r => {
    const baseSev = r.severity || "warn";
    const eff = (overrides && overrides[r.id]) || baseSev;
    const advisory = (r.kind || "builtin") === "llm";
    const cls = sevCls(eff, advisory, null);
    const label = sevLabel(eff, advisory, null);
    const upgraded = overrides && overrides[r.id] && overrides[r.id] !== baseSev;
    const kind = r.kind || "builtin";
    const c = r.check || {};
    let kindTxt = "";
    if (kind === "command") kindTxt = "运行命令：" + ((c.cmd || []).join(" "));
    else if (kind === "script") kindTxt = "运行脚本：" + (c.entry || "");
    else if (kind === "llm") kindTxt = "AI 审阅";
    else if (kind === "prompt") kindTxt = "提示词（不执行检查）";
    return `<li class="chk-rule"><span class="pill ${cls}">${esc(label)}</span><span class="chk-rule-title">${esc(r.title || r.message || r.id)}${upgraded ? ` <span class="chk-up">已从「${esc(sevLabel(baseSev, false, null))}」升级为「拦截」</span>` : ""}</span>${kindTxt ? `<span class="chk-rule-kind">${esc(kindTxt)}</span>` : ""}</li>`;
  }).join("");
  const cmdN = rules.filter(r => r && r.kind === "command").length;
  const instN = rules.filter(r => r && r.kind === "builtin" && typeof r.id === "string" && r.id.endsWith(".installed")).length;
  const isMethPack = String(pk.author || "").startsWith("methodology:");
  const progN = isMethPack ? Math.min(instN, cmdN) : 0;
  const subTxt = progN ? ` · 由 ${progN} 个检查程序生成（每个检查程序生成 2 条规则：已接入项目、运行通过）` : (cmdN ? ` · 含运行命令 ${cmdN} 条` : "");
  const head = showName === false ? "" : `<div class="chk-pack-name">规则包《${esc(pk.name)}》（${esc(pid)}）· ${rules.length} 条规则${subTxt}</div>${pk.dir ? `<div class="chk-path">位置：${esc(pk.dir)}</div>` : ""}`;
  return head + `<ul class="chk-rules">${lis || '<li class="chk-rule"><span class="meta">无可读取的规则清单</span></li>'}</ul>`;
}

async function loadChecks() {
  const tree = document.getElementById("checks-tree");
  if (!tree || !CUR) return;
  try {
    const [sD, rD, mD] = await Promise.all([api("GET", "/api/v1/strategies"), api("GET", "/api/v1/rulepacks"), api("GET", "/api/v1/methodologies")]);
    STRATS = (sD && sD.strategies) || [];
    METHS = (mD && mD.methodologies) || [];
    const need = new Set();
    (CUR.strategies || []).forEach(sid => { const s = STRATS.find(x => x.id === sid); ((s && s.rulepacks) || []).forEach(pid => need.add(pid)); });
    (CUR.rulepacks || []).forEach(pid => need.add(pid));
    (CUR.methodologies || []).forEach(mid => { const m = METHS.find(x => x.id === mid); ((m && m.rulepacks) || []).forEach(pid => need.add(pid)); });
    for (const pid of need) {
      if (CUR_PACKS[pid]) continue;
      const d = await api("GET", "/api/v1/rulepacks/" + encodeURIComponent(pid));
      if (d && d.ok) CUR_PACKS[pid] = { name: (d.manifest && d.manifest.name) || (d.pack && d.pack.name) || pid, rules: (d.manifest && d.manifest.rules) || [], author: (d.manifest && d.manifest.author) || "", composed: !!(d.pack && d.pack.composed), dir: (d.pack && d.pack.install_path) || "", scope: (d.pack && d.pack.scope) || "generic", project: (d.pack && d.pack.project) || "" };
      else CUR_PACKS[pid] = { name: pid, rules: [] };
    }
    const groups = [];
    for (const pid of (CUR.rulepacks || [])) {
      const pk = CUR_PACKS[pid] || {};
      const srcTxt = (pk.composed ? "组合包（规则复用自其他规则包）" : (String(pk.author || "").startsWith("methodology:") ? "来自方法论《" + String(pk.author).slice("methodology:".length) + "》" : "绑定的规则包")) + (pk.scope === "project" ? " · 项目级（仅本项目可用）" : "");
      groups.push(`<div class="chk-group">
        <div class="chk-head"><span class="chk-kind pack">规则包</span><span class="chk-meta">${esc(srcTxt)}</span>
          <button class="mini chip-x chk-detach" data-kind="rulepacks" data-id="${esc(pid)}">解绑</button></div>
        ${packRulesHtml(pid, {})}
      </div>`);
    }
    for (const mid of (CUR.methodologies || [])) {
      const m = METHS.find(x => x.id === mid) || { id: mid, name: mid, rulepacks: [], program_count: 0, gate_count: 0, redline_count: 0 };
      const mPacks = m.rulepacks || [];
      const mRules = mPacks.reduce((n, pid) => n + (((CUR_PACKS[pid] || {}).rules || []).length), 0);
      const mProg = m.program_count || 0;
      const gateN = m.gate_count || 0, redN = m.redline_count || 0;
      const autoTxt = mPacks.length
        ? `已加载：规则包 ${mPacks.length} 个（${mPacks.join("、")}）· 实际检查 ${mRules} 条规则${mProg ? `（来自 ${mProg} 个检查程序，每个检查程序生成 2 条规则：已接入项目、运行通过）` : ""}`
        : "该方法论未生成可检查的规则包，无法自动检查";
      const textTxt = (gateN || redN) ? `；文字要求：${gateN} 条门禁${redN ? `、${redN} 条红线` : ""}，为对照用文字标准，不自动检查` : "";
      groups.push(`<div class="chk-group">
        <div class="chk-head"><span class="chk-kind method">方法论</span><b class="chk-name">${esc(m.name || m.id)}</b>
          <span class="chk-meta">绑定即使用其规则包，并将检查程序复制进项目</span>
          <button class="mini chip-x chk-detach" data-kind="methodologies" data-id="${esc(mid)}">解绑</button></div>
        <div class="chk-note">${esc(autoTxt)}${esc(textTxt)}</div>
        ${mPacks.map(pid => packRulesHtml(pid, {})).join("")}
      </div>`);
    }
    CHECKS_READY = true;
    if (!groups.length) {
      tree.innerHTML = `<div class="hint warn" style="margin:0">该项目尚未绑定检查内容：请点击右上角「＋ 绑定检查内容」，选择规则包或方法论后即可执行检查。</div>`;
      renderProgs();
      return;
    }
    tree.innerHTML = groups.join("");
    tree.querySelectorAll(".chip-x").forEach(b => b.onclick = () => unbindChip(b.dataset.kind, b.dataset.id));
    renderProgs();
  } catch (e) {
    tree.innerHTML = `<div class="hint bad" style="margin:0">检查内容加载失败：${esc(e)}</div>`;
  }
}

function renderProgs() {
  const el = document.getElementById("ctl-progs");
  if (!el) return;
  if (!CHECKS_READY) { el.innerHTML = '<span class="ctl-sub">正在加载</span>'; return; }
  const cmdRules = [], scriptRules = [];
  let builtin = 0;
  const collect = (pid, ov) => {
    const pk = CUR_PACKS[pid];
    if (!pk) return;
    (pk.rules || []).forEach(r => {
      const kind = r.kind || "builtin";
      const c = r.check || {};
      if (kind === "command") cmdRules.push((c.cmd || []).join(" "));
      else if (kind === "script") scriptRules.push(c.entry || "");
      else if (kind === "llm") { /* AI 审阅只算参考 */ }
      else builtin++;
    });
  };
  (CUR.strategies || []).forEach(sid => { const s = STRATS.find(x => x.id === sid); ((s && s.rulepacks) || []).forEach(pid => collect(pid, (s && s.severity_overrides) || {})); });
  (CUR.rulepacks || []).forEach(pid => collect(pid, {}));
  (CUR.methodologies || []).forEach(mid => { const m = METHS.find(x => x.id === mid); ((m && m.rulepacks) || []).forEach(pid => collect(pid, {})); });
  const bits = ["内置规则 " + builtin + " 条"];
  if (cmdRules.length) bits.push("运行命令 " + cmdRules.length + " 个：" + cmdRules.map(x => "<code>" + esc(x) + "</code>").join("、"));
  if (scriptRules.length) bits.push("运行脚本 " + scriptRules.length + " 个：" + scriptRules.map(x => "<code>" + esc(x) + "</code>").join("、"));
  el.innerHTML = bits.join("<br>") + '<div class="ctl-sub" style="margin-top:4px">每条规则的检查内容见下方「检查内容与规则」区块</div>';
}

async function refreshLive() {
  if (!CUR) return;
  const L = await api("GET", `/api/v1/projects/${encodeURIComponent(PID)}/live`);
  if (!L || L.ok === false) return;
  const ck = !!(L.checking && L.checking.checking);
  const ckPill = document.getElementById("p-checking-pill");
  if (ckPill) ckPill.hidden = !ck;
  const parts = [];
  if (CUR.paused) {
    parts.push('<span class="pill gray">已暂停监理</span> 暂停期间看板不监听文件，AI 钩子不拦截，查询状态时不自动补检；可点击右上角「启动监理」恢复');
  } else if (ck) {
    parts.push(`<span class="pill blue">正在检查</span> ${esc(triggerLabel((L.checking || {}).trigger))} · 开始于 ${esc(fmtTime((L.checking || {}).since))}`);
  } else if (L.watch && L.watch.alive) {
    parts.push('<span class="pill green">文件监听中</span> 文件修改后约 ' + Math.max(2, Math.ceil(Number(L.watch.debounce || 0) + 2)) + ' 秒内自动重新检查');
  } else {
    parts.push('<span class="pill yellow">文件监听未运行</span> 保持 <code>supervision start</code> 运行即可自动监听文件');
  }
  const per = (L.hooks && L.hooks.project) || {};
  const globalOn = Object.values((L.hooks && L.hooks.global) || {}).some(v => v && v.installed);
  const projOn = Object.values(per).some(v => v && v.installed);
  if (projOn) parts.push('<span class="pill green">Agent 钩子已安装</span> AI 每次修改文件后自动检查，拦截问题回传给 AI 修复');
  else if (globalOn) parts.push('<span class="pill green">Agent 钩子已安装（全局）</span> AI 每次修改文件后自动检查');
  else parts.push('<span class="pill gray">Agent 钩子未安装</span> 安装后 AI 修改文件即自动检查，拦截项未修复完成不会结束');
  const lineEl = document.getElementById("auto-line");
  if (lineEl) lineEl.innerHTML = parts.join("　");
  const fb = document.getElementById("btn-check-fallback");
  // 暂停时仅保留「启动监理」；未暂停且看板在监听文件时隐藏该按钮，避免并排出现两个含义相近的按钮
  if (fb) fb.hidden = !!CUR.paused || !!(L.watch && L.watch.alive);
  const btn = document.getElementById("btn-hook");
  if (btn) {
    btn.textContent = projOn ? "删除 Agent 钩子" : (globalOn ? "为本项目单独安装钩子" : "为 AI 安装自动检查钩子");
    btn.title = projOn
      ? "仅删除 AI 侧的自动检查与拦截钩子配置（本项目内写入的钩子配置）；看板文件监听不受影响；如需全部停用请使用右上角「暂停监理」"
      : "为 AI 安装自动检查钩子：AI 每次修改文件后自动检查，拦截问题回传，未修复完成不会结束";
  }
  const st = L.stats || {};
  const lc = st.last_check || null;
  const lastEl = document.getElementById("ctl-last");
  if (lastEl) {
    if (lc) {
      const lanesTxt = (lc.lanes || []).map(l => {
        const s2 = l.summary || {};
        return `${esc(l.lane)}：${esc(shortStatus(l.status))}（拦截 ${s2.block || 0} · 提醒 ${s2.warn || 0} · 人工确认 ${s2.review || 0} · 通过 ${s2.pass || 0}）`;
      }).join("<br>");
      lastEl.innerHTML = `<div class="ctl-big">${esc(fmtTime(lc.at))} · ${esc(triggerLabel(lc.trigger))}触发 · 耗时 ${lc.duration_ms || 0} ms</div><div class="ctl-sub">${lanesTxt}</div>`;
    } else {
      lastEl.innerHTML = '<span class="ctl-sub">暂无检查记录：保持看板运行将自动检查；自动监理未运行时，右上角将显示「重新检查」按钮。</span>';
    }
  }
  const feed = document.getElementById("live-feed");
  if (feed) {
    const acts = L.activity || [];
    feed.innerHTML = acts.length ? acts.slice(0, 12).map(a => `<div class="live-item"><span class="live-time">${esc(fmtTime(a.ts).slice(5))}</span><span class="live-src ${a.source === "AI 助手" ? "mcp" : ""}">${esc(a.source || "")}</span><span class="live-text">${esc(a.text)}</span></div>`).join("") : '<div class="live-empty">暂无动态：执行检查、发布前验收或 AI 助手通过 MCP 调用时，此处实时更新记录。</div>';
  }
  const at = lc ? lc.at : null;
  if (LIVE_READY && at !== LIVE_LAST_CHECK) {
    LIVE_LAST_CHECK = at;
    load(); loadJournal(1);
  }
  LIVE_LAST_CHECK = at; LIVE_READY = true;
}

if (document.getElementById("btn-hook")) document.getElementById("btn-hook").onclick = async () => {
  const btn = document.getElementById("btn-hook");
  const msg = document.getElementById("auto-msg");
  const a = await api("GET", "/api/v1/auto");
  const hk = (a && a.hooks) || {};
  const per = (hk.projects || {})[PID] || {};
  const projOn = Object.values(per).some(v => v && v.installed);
  const action = projOn ? "uninstall" : "install";
  const picked = await hookAgentPicker({ action, project: PID });
  if (!picked) return;
  if (!picked.agents.length) { msg.className = "hint info"; msg.textContent = "当前没有可删除的 Agent 钩子。"; return; }
  btn.disabled = true;
  try {
    const r = await api("POST", "/api/v1/agent-hooks", { action, project: PID, scope: "project", agents: picked.agents });
    if (!r || !r.ok) { msg.className = "hint bad"; msg.textContent = "操作失败，请稍后重试：" + ((r && r.error) || "未知错误"); return; }
    msg.className = "hint ok";
    msg.textContent = action === "uninstall" ? "已删除所选的 Agent 钩子，其他设置保留；看板文件监听不受影响。" : "已安装所选的 Agent 钩子。AI 下次会话开始时生效：每次修改文件后自动检查，拦截问题回传给 AI 修复，未修复完成不会结束。";
  } finally { btn.disabled = false; }
  await refreshLive();
};

async function load() {
  const data = await api("GET", "/api/v1/projects");
  const p = (data.projects || []).find(x => x.id === PID);
  if (!p) {
    document.getElementById("p-missing").hidden = false;
    document.getElementById("p-body").hidden = true;
    document.getElementById("p-title").textContent = "未找到该项目";
    return;
  }
  CUR = p;
  PENDING_NUDGES = new Set((p.pending_nudges || []).map(n => `${n.rule}|${n.file || ""}`));
  let report = null;
  if (p.summary) { const r = await api("GET", `/api/v1/projects/${encodeURIComponent(PID)}/report`); if (r && !r.error) report = r; }
  document.getElementById("p-title").textContent = p.name;
  document.getElementById("p-path").textContent = p.path + " · " + p.id;
  const supPill = document.getElementById("p-sup-pill");
  supPill.className = "pill " + (p.paused ? "gray" : "green");
  supPill.textContent = p.paused ? "已暂停监理" : "监理中";
  document.getElementById("p-checking-pill").hidden = !p.checking;
  document.getElementById("p-time").textContent = (report && report.generated_at) || p.generated_at ? "最近检查 " + fmtTime((report && report.generated_at) || p.generated_at) : "尚未检查：保持看板运行将自动检查，也可点击右上角「重新检查」";
  const s = (report && report.summary) || p.summary;
  const vd = verdictLine(p);
  document.getElementById("p-verdict").innerHTML = `<span class="dot ${esc(vd.cls)}"></span><span>${esc(vd.text)}</span>`;
  document.getElementById("p-funnel").innerHTML = funnelStatsHtml(p.stats || {});
  document.getElementById("p-funnel-note").textContent = FUNNEL_NOTE;
  document.getElementById("p-counts").innerHTML = s ? `
    <span class="stat red" title="最近一次检查中必须修复的拦截项"><b>${s.block}</b>条拦截（必须修复）</span>
    <span class="stat yellow" title="最近一次检查中的提醒项：不拦截，但建议处理"><b>${s.warn}</b>条提醒</span>
    <span class="stat blue" title="最近一次检查中的人工确认项：发布前验收要求人工确认时需本人签核"><b>${s.review}</b>条人工确认</span>
    <span class="stat green" title="最近一次检查中通过的规则数"><b>${s.pass}</b>条规则通过</span>
    <span class="stat gray" title="最近一次检查中已被限时豁免的项"><b>${s.waived}</b>条已豁免</span>${s.baselined ? `<span class="stat gray" title="存量基线内的旧问题：不阻断，不计入当前问题"><b>${s.baselined}</b>条基线内（存量）</span>` : ""}${s.error ? `<span class="stat gray" title="检查出错（规则参数、程序异常等）：不计为拦截，仍需查看"><b>${s.error}</b>条检查出错</span>` : ""}` : "";
  const hkWarn = document.getElementById("hook-warn");
  if (hkWarn) {
    const hk = p.hooks || {};
    if (hk.installed || p.paused) hkWarn.innerHTML = "";
    else hkWarn.innerHTML = `<div class="hint warn" style="margin:0 0 12px">⚠ 该项目尚未为 AI 安装「自动检查钩子」：AI 写入或修改文件时不会自动触发检查，拦截问题也不会回传给 AI；当前仅看板文件监听生效。<button class="mini" id="hook-warn-install" style="margin-left:8px">安装 Agent 钩子</button><div class="meta" style="margin:4px 0 0">安装后：AI 每次修改文件后自动检查，拦截问题回传，未修复完成不会结束；WorkBuddy / Codex 需在其 /hooks 面板再信任一次。</div></div>`;
    const hb = document.getElementById("hook-warn-install");
    if (hb) hb.onclick = async () => {
      const picked = await hookAgentPicker({ action: "install", project: PID });
      if (!picked || !picked.agents.length) return;
      hb.disabled = true; hb.textContent = "正在安装";
      const r = await api("POST", "/api/v1/agent-hooks", { action: "install", project: PID, scope: "project", agents: picked.agents });
      await load(); refreshLive();
      document.getElementById("p-msg").innerHTML = r && r.ok
        ? '<div class="hint ok">已为该项目安装所选的 Agent 钩子：AI 修改文件后自动检查，拦截问题回传，未修复完成不会结束。</div>'
        : `<div class="hint bad">安装失败：${esc((r && r.error) || "未知错误")}</div>`;
    };
  }
  const dl = p.deliverable || {};
  const dEl = document.getElementById("p-deliver");
  if (dl.ok) {
    const t = (report && report.generated_at) || p.generated_at;
    dEl.innerHTML = `<div class="gate-banner ok"><div class="g-title">✓ 当前可交付</div><div>自动判定：最新代码检查通过、无未豁免拦截项、人工确认项均已签核${t ? "（检查时间 " + esc(fmtTime(t)) + "）" : ""}。</div></div>`;
  } else {
    dEl.innerHTML = `<div class="gate-banner bad"><div class="g-title">✗ 不可交付</div><div>自动判定：${esc(deliverReasonsText(dl))}。检查完成后将自动更新，无需手动操作。</div></div>`;
  }
  document.getElementById("p-lanes").innerHTML = (p.lanes || []).length > 1 ? "该项目包含 " + p.lanes.length + " 条检查通道：" + p.lanes.map(l => `<span class="pill ${esc(l.status)}" style="margin-right:4px">${esc(l.lane)} · ${esc(statusLabel(l.status))}</span>`).join(" ") : "";
  const findings = (report && report.findings) || p.findings || [];
  const boundAnything = (p.rulepacks || []).length || (p.methodologies || []).length || (p.strategies || []).length;
  if (!boundAnything) {
    document.getElementById("findings").innerHTML = `<div class="hint warn" style="margin:0">该项目尚未绑定检查内容：点击下方「＋ 绑定检查内容」，选择后即可按清单执行检查。</div>`;
  } else if (!s) {
    document.getElementById("findings").innerHTML = `<div class="hint info" style="margin:0">尚未检查：保持看板运行将自动检查，也可点击右上角「重新检查」。</div>`;
  } else if (!findings.length) {
    document.getElementById("findings").innerHTML = `<div class="hint ok" style="margin:0">本次检查未发现问题。${s && s.baselined ? `（另有 ${s.baselined} 条属存量基线，不阻断）` : ""}</div>`;
  } else {
    const blNote = s && s.baselined ? `<div class="meta" style="margin-top:8px">另有 ${s.baselined} 条问题属<b>存量基线</b>：为旧问题，不阻断、不计入当前问题；修复后可使用 supervision baseline update 收紧基线。</div>` : "";
    document.getElementById("findings").innerHTML = findings.map(findingCard).join("") + blNote;
  }
  document.querySelectorAll(".f-waive").forEach(b => b.onclick = () => openWaive(b.dataset.rule, b.dataset.file));
  document.querySelectorAll(".f-confirm").forEach(b => b.onclick = () => openSign(b.dataset.rule, b.dataset.file));
  document.querySelectorAll(".f-nudge").forEach(b => b.onclick = async () => {
    b.disabled = true; b.textContent = "正在登记";
    const r = await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/nudge`, {
      rule: b.dataset.rule, file: b.dataset.file || null, glob: b.dataset.file || "**/*",
      message: b.dataset.msg || "", fix: b.dataset.fix || "",
    });
    if (!r.ok) {
      b.disabled = false; b.textContent = "督促 AI 修复";
      document.getElementById("p-msg").innerHTML = `<div class="hint bad">督促登记失败：${esc(r.error || "")}</div>`;
      return;
    }
    document.getElementById("p-msg").innerHTML = `<div class="hint ok">已登记督促「${esc(b.dataset.rule)}」：AI 下次查询状态或写文件钩子触发时必须优先处理该条；看板无法直接向 AI 对话框发送消息。</div>`;
    await load();
  });
  document.querySelectorAll(".f-mute").forEach(b => b.onclick = async () => {
    const ok = await uiConfirm({
      title: "删除这条检查项？",
      lines: ["删除后，后续检查不再提示这条问题；不修改代码，不改变规则。", "可在下方「已删除的检查项」中点击「恢复」重新启用。"],
      okText: "删除",
    });
    if (!ok) return;
    const r = await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/mute`, { rule: b.dataset.rule, glob: b.dataset.file || "**/*" });
    if (!r.ok) { document.getElementById("p-msg").innerHTML = `<div class="hint bad">删除失败：${esc(r.error || "")}</div>`; return; }
    document.getElementById("p-msg").innerHTML = `<div class="hint ok">已删除该条检查项，可在下方「已删除的检查项」中点击「恢复」。</div>`;
    await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {});
    await load();
  });
  const pauseBtn = document.getElementById("btn-pause");
  pauseBtn.textContent = p.paused ? "启动监理" : "暂停监理";
  pauseBtn.title = p.paused ? "恢复该项目的自动监理：看板文件监听、AI 钩子、状态查询自动补检" : "暂停该项目的自动监理：看板不再监听文件、AI 钩子不再拦截、查询状态时不自动补检；可随时点击「启动监理」恢复";
  const eff = (w) => w.status === "active" ? (w.days == null ? "生效中（长期）" : `生效中（剩余 ${w.days} 天）`) : `已过期 ${w.days} 天`;
  const wl = document.getElementById("w-list"), sl = document.getElementById("s-list");
  document.getElementById("w-count").textContent = (p.waivers || []).length;
  document.getElementById("s-count").textContent = (p.signoffs || []).length;
  wl.innerHTML = (p.waivers || []).map(w => `<div class="waiver-row"><span class="tag ${w.status === "active" ? "active" : "expired"}">${esc(eff(w))}</span><code>${esc(w.rule)}</code> @ ${esc(w.glob || "**/*")} — ${esc(w.reason || "")} · ${esc(w.owner || "-")} · 到期 ${esc(w.expires || "长期")} <button class="mini w-unwaive" data-rule="${esc(w.rule)}" data-glob="${esc(w.glob || "**/*")}">恢复检查</button></div>`).join("") || `<div class="meta">暂无豁免记录</div>`;
  wl.querySelectorAll(".w-unwaive").forEach(b => b.onclick = async () => {
    const ok = await uiConfirm({
      title: "恢复该条检查",
      lines: [`将取消这条豁免记录：${b.dataset.rule} @ ${b.dataset.glob}，检查立即重新生效。`],
      okText: "恢复检查",
    });
    if (!ok) return;
    await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/waiver_remove`, { rule: b.dataset.rule, glob: b.dataset.glob });
    document.getElementById("p-msg").innerHTML = `<div class="hint ok">已恢复检查：${esc(b.dataset.rule)}</div>`;
    await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {});
    await load();
  });
  sl.innerHTML = (p.signoffs || []).map(w => `<div class="waiver-row"><span class="tag ${w.status === "active" ? "active" : "expired"}">${esc(eff(w))}</span><code>${esc(w.rule)}</code> @ ${esc(w.glob || "**/*")} — ${esc(w.reason || "")} · ${esc(w.owner || "-")} · 到期 ${esc(w.expires || "长期")}</div>`).join("") || `<div class="meta">暂无人工确认记录</div>`;
  const ml = document.getElementById("m-list");
  document.getElementById("m-count").textContent = (p.mutes || []).length;
  ml.innerHTML = (p.mutes || []).map(m => `<div class="waiver-row"><code>${esc(m.rule)}</code> @ ${esc(m.glob || "**/*")} <button class="mini m-restore" data-rule="${esc(m.rule)}" data-glob="${esc(m.glob || "**/*")}">恢复</button></div>`).join("") || `<div class="meta">暂无已删除的检查项</div>`;
  ml.querySelectorAll(".m-restore").forEach(b => b.onclick = async () => {
    await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/mute_remove`, { rule: b.dataset.rule, glob: b.dataset.glob });
    document.getElementById("p-msg").innerHTML = `<div class="hint ok">已恢复该条检查。</div>`;
    await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {});
    await load();
  });
  await loadJournal(1);
  await loadHistory();
  loadChecks();
  loadTrend();
  refreshLive();
}

async function loadTrend() {
  const bars = document.getElementById("trend-bars"), tr = document.getElementById("top-rules");
  if (!bars) return;
  try {
    const data = await api("GET", "/api/v1/insights");
    const p = ((data && data.projects) || []).find(x => x.id === PID);
    if (!p) { bars.innerHTML = `<span class="meta">暂无趋势数据</span>`; tr.textContent = ""; return; }
    const hist = (p.history || []).slice(-40);
    bars.innerHTML = hist.length ? hist.map(h => {
      const bad = (h.block || 0) + (h.warn || 0) + (h.review || 0) + (h.error || 0);
      const height = Math.max(6, Math.min(50, 8 + bad * 6));
      const cls = h.block ? "red" : bad ? "yellow" : "green";
      return `<span class="t-bar ${cls}" style="height:${height}px" title="${esc(fmtTime(h.generated_at))} · 拦截 ${h.block || 0} · 提醒 ${h.warn || 0} · 人工确认 ${h.review || 0} · 豁免 ${h.waived || 0}"></span>`;
    }).join("") : `<span class="meta">暂无检查记录</span>`;
    const rules = p.top_rules || [];
    tr.innerHTML = rules.length
      ? "历次报告中最常命中的规则：" + rules.map(r => `<span class="tag-chip" style="margin:2px 4px 0 0">${esc(r.rule_id)} × ${r.count}</span>`).join(" ")
      : "暂无命中记录";
  } catch (e) {
    bars.innerHTML = `<span class="meta">趋势数据加载失败</span>`;
  }
}

function openWaive(rule, file) {
  WAIVE_CTX = { rule, file };
  document.getElementById("waive-target").textContent = "规则：" + rule + " · 文件：" + (file || "整个项目");
  document.getElementById("waive-reason").value = "";
  document.getElementById("waive-term").value = "forever";
  document.getElementById("waive-expires").value = "";
  document.getElementById("waive-expires-wrap").hidden = true;
  document.getElementById("waive-msg").textContent = "";
  document.getElementById("waive-modal").hidden = false;
}
document.getElementById("waive-term").onchange = () => {
  const custom = document.getElementById("waive-term").value === "custom";
  document.getElementById("waive-expires-wrap").hidden = !custom;
};
document.getElementById("waive-cancel").onclick = () => { document.getElementById("waive-modal").hidden = true; };
document.getElementById("waive-save").onclick = async () => {
  const msg = document.getElementById("waive-msg");
  const reason = document.getElementById("waive-reason").value.trim() || "手动忽略";
  const term = document.getElementById("waive-term").value;
  let expires = "";
  if (term === "custom") {
    expires = document.getElementById("waive-expires").value.trim();
    if (!expires) { msg.className = "hint warn"; msg.textContent = "选择自定义日期后需填写到期日期（YYYY-MM-DD）。"; return; }
  } else if (term !== "forever") {
    const d = new Date(Date.now() + Number(term) * 86400000);
    expires = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  const r = await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/waivers`, {
    rule: WAIVE_CTX.rule, glob: WAIVE_CTX.file || "**/*", reason, expires, owner: document.getElementById("waive-owner").value.trim(),
  });
  if (!r.ok) { msg.className = "hint bad"; msg.textContent = "保存失败：" + (r.error || "请检查所填内容"); return; }
  document.getElementById("waive-modal").hidden = true;
  document.getElementById("p-msg").innerHTML = `<div class="hint ok">${expires ? `已加入豁免记录：${esc(expires)} 到期前不再提示。` : "已加入豁免记录：长期有效，可在下方记录中点击「恢复检查」取消。"}</div>`;
  await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {});
  await load();
};
function openSign(rule, file) {
  SIGN_CTX = { rule, file };
  document.getElementById("sign-target").textContent = "规则：" + rule + " · 文件：" + (file || "整个项目");
  document.getElementById("sign-reason").value = "";
  document.getElementById("sign-msg").textContent = "";
  document.getElementById("sign-modal").hidden = false;
}
document.getElementById("sign-cancel").onclick = () => { document.getElementById("sign-modal").hidden = true; };
document.getElementById("sign-save").onclick = async () => {
  const msg = document.getElementById("sign-msg");
  const reason = document.getElementById("sign-reason").value.trim();
  if (!reason) { msg.className = "hint warn"; msg.textContent = "请填写确认理由。"; return; }
  const body = { rule: SIGN_CTX.rule, glob: SIGN_CTX.file || "**/*", reason, owner: document.getElementById("sign-owner").value.trim() };
  const exp = document.getElementById("sign-expires").value.trim();
  if (exp) body.expires = exp;
  const r = await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/signoffs`, body);
  if (!r.ok) { msg.className = "hint bad"; msg.textContent = "确认记录保存失败：" + (r.error || "请填写确认理由"); return; }
  document.getElementById("sign-modal").hidden = true;
  document.getElementById("p-msg").innerHTML = `<div class="hint ok">已确认，并已重新检查。</div>`;
  await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {});
  await load();
};

async function unbindChip(kind, id) {
  const names = { rulepacks: "规则包", methodologies: "方法论", strategies: "策略" };
  const ok = await uiConfirm({
    title: `解绑「${id}」`,
    lines: [`仅从本项目取消绑定该${names[kind]}；其仍保留在监理库中，可随时重新绑定。`, "后续检查不再包含它（历史报告保留）。", kind === "methodologies" ? "已复制到项目内的检查脚本文件不会被删除。" : "不会修改项目内的任何文件。"],
    okText: "解绑",
  });
  if (!ok) return;
  const r = await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/${kind}`, { remove: [id] });
  if (!r.ok) { document.getElementById("p-msg").innerHTML = `<div class="hint bad">解绑失败：${esc(r.error || "")}</div>`; return; }
  document.getElementById("p-msg").innerHTML = `<div class="hint ok">已解绑「${esc(id)}」，并重新检查。</div>`;
  await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {});
  await load();
}

async function openBind() {
  const [rpD, mD] = await Promise.all([api("GET", "/api/v1/rulepacks"), api("GET", "/api/v1/methodologies")]);
  const curRp = new Set((CUR && CUR.rulepacks) || []);
  const curM = new Set((CUR && CUR.methodologies) || []);
  const group = (title, kind, items, curSet) => {
    if (!items.length) return "";
    return `<h3>${esc(title)}</h3><div class="pick-list">` + items.map(it => {
      const on = curSet.has(it.id);
      return `<label class="pick-card ${on ? "on" : ""}"><input type="checkbox" data-kind="${kind}" value="${esc(it.id)}" ${on ? "checked" : ""} ${it._disabled ? "disabled" : ""}>
        <span><span class="pk-name">${esc(it._name)}</span> <span class="pk-meta">${esc(it._meta)}</span><div class="pk-desc">${esc(it._desc || "")}</div></span></label>`;
    }).join("") + `</div>`;
  };
  const allPacks = rpD.packs || [];
  const allMeths = mD.methodologies || [];
  const hidden = allPacks.filter(p => p.scope === "project" && p.project !== PID).length + allMeths.filter(m => m.scope === "project" && m.project !== PID).length;
  const packs = allPacks.filter(p => p.scope !== "project" || p.project === PID).map(p => {
    const auth = String(p.author || "");
    const tag = p.scope === "project" ? "项目级 · 仅本项目可用" : (p.composed ? "组合包" : (auth.startsWith("methodology:") ? "来自方法论《" + auth.slice("methodology:".length) + "》" : "规则包"));
    const cmdTxt = (p.command_count || 0) > 0 ? " · 含运行命令 " + p.command_count + " 条" : "";
    return { id: p.id, _name: p.name || p.id, _meta: tag + " · " + p.rule_count + " 条规则" + cmdTxt, _desc: p.description };
  });
  const meths = allMeths.filter(m => m.scope !== "project" || m.project === PID).map(m => ({ id: m.id, _name: m.name || m.id, _meta: (m.scope === "project" ? "项目级 · 仅本项目可用 · " : "") + `方法论 · 自动检查：${m.program_count} 个检查程序 · 文字要求：${m.gate_count} 条门禁、${m.redline_count || 0} 条红线` + ((m.rulepacks || []).length ? " · 绑定即使用其规则包并接入检查程序" : " · 只有清单，不能绑定"), _desc: m.description, _disabled: !(m.rulepacks || []).length }));
  const body = group("规则包（可多选，全部生效）", "rulepack", packs, curRp) + group("方法论（整套做法：绑定即使用其规则包并接入检查程序）", "methodology", meths, curM);
  const hiddenNote = hidden ? `<div class="meta" style="margin:0 0 6px">另有 ${hidden} 个属于其他项目的项目级内容，不在此列出（其他项目不能勾选，也不能引用）。</div>` : "";
  document.getElementById("bind-pick").innerHTML = hiddenNote + (body || `<div class="hint info" style="margin:0">监理库暂无检查内容：请前往「监理库」导入规则包或方法论，或先返回「我的项目」点击「生成示例项目」。</div>`);
  document.querySelectorAll("#bind-pick input").forEach(cb => cb.onchange = () => cb.closest(".pick-card").classList.toggle("on", cb.checked));
  const bm = document.getElementById("bind-msg"); bm.className = "meta"; bm.textContent = "";
  document.getElementById("bind-modal").hidden = false;
}
document.getElementById("btn-bind").onclick = () => openBind();
document.getElementById("bind-close").onclick = () => { document.getElementById("bind-modal").hidden = true; };
function diffSel(cur, sel) {
  const a = new Set(cur || []), b = new Set(sel || []);
  return { add: [...b].filter(x => !a.has(x)), remove: [...a].filter(x => !b.has(x)) };
}
document.getElementById("bind-save").onclick = async () => {
  const msg = document.getElementById("bind-msg");
  const sel = (kind) => [...document.querySelectorAll(`#bind-pick input[data-kind="${kind}"]:checked`)].map(x => x.value);
  const rpD = diffSel(CUR.rulepacks, sel("rulepack"));
  const mD = diffSel(CUR.methodologies, sel("methodology"));
  const sD = diffSel(CUR.strategies, sel("strategy"));
  const calls = [];
  if (rpD.add.length || rpD.remove.length) calls.push(api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/rulepacks`, rpD));
  if (mD.add.length || mD.remove.length) calls.push(api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/methodologies`, mD));
  if (sD.add.length || sD.remove.length) calls.push(api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/strategies`, sD));
  if (!calls.length) { msg.className = "meta"; msg.textContent = "无改动"; return; }
  const results = await Promise.all(calls);
  const failed = results.find(r => r && r.ok === false);
  if (failed) { msg.className = "hint bad"; msg.textContent = "保存失败：" + (failed.error || JSON.stringify(failed)); return; }
  for (const mid of mD.add) await api("POST", "/api/v1/methodologies/apply", { id: mid, project: PID });
  document.getElementById("bind-modal").hidden = true;
  document.getElementById("p-msg").innerHTML = `<div class="hint ok">已保存，正在重新检查。</div>`;
  await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {});
  await load();
};

document.getElementById("btn-check-fallback").onclick = async () => {
  const b = document.getElementById("btn-check-fallback");
  b.disabled = true; b.textContent = "正在检查";
  try { await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/check`, {}); }
  finally {
    b.disabled = false; b.textContent = "重新检查";
    await load();
    document.getElementById("p-msg").innerHTML = `<div class="hint ok">已重新检查，进度与「可交付」判定已刷新。</div>`;
  }
};
document.getElementById("btn-pause").onclick = async () => {
  if (!CUR) return;
  if (CUR.paused) {
    await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/resume`, {});
    await load();
    return;
  }
  const ok = await uiConfirm({
    title: "暂停该项目的监理",
    lines: [
      "暂停后：看板不再监听该项目文件，AI 写入文件不会被自动检查与拦截，查询状态时也不自动补检。",
      "不会修改项目内的任何文件；恢复请点击「启动监理」。",
    ],
    okText: "暂停监理",
    danger: true,
  });
  if (!ok) return;
  await api("POST", `/api/v1/projects/${encodeURIComponent(PID)}/pause`, {});
  await load();
};
document.getElementById("btn-remove").onclick = async () => {
  const ok = await uiConfirm({
    title: `删除项目登记「${CUR ? CUR.name : PID}」`,
    lines: ["将删除：本平台内该项目的检查结果、历史报告、豁免与确认记录、监理日志。", "不会修改：项目文件夹内的任何文件。", "如需重新监理：再次登记同一文件夹即可，历史记录不会恢复。"],
    okText: "删除登记",
    danger: true,
  });
  if (!ok) return;
  await api("DELETE", `/api/v1/projects/${encodeURIComponent(PID)}`);
  location.href = "/";
};
document.getElementById("btn-report").onclick = () => toggleReport();
document.getElementById("hist-sel").onchange = () => { const b = document.getElementById("report-body"); if (!b.hidden) toggleReport().then(() => toggleReport()); };
document.getElementById("lane-sel").onchange = async () => { await loadHistory(); };

initHeader().then(h => {
  if (!h.watch) return;
  const es = new EventSource("/api/v1/events");
  let timer = null;
  es.addEventListener("update", (ev) => {
    try { const d = JSON.parse(ev.data || "{}"); if (d.project && d.project !== PID) return; } catch (e) {}
    if (timer) return;
    timer = setTimeout(() => { timer = null; load(); }, 300);
  });
});
load();
setInterval(() => { if (!document.hidden && CUR) refreshLive(); }, 4000);
</script>
</body>
</html>
"""
)


LIBRARY_HTML = (
    """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%233b5bdb'/%3E%3Cpath d='M7 12.5l3 3 7-7' fill='none' stroke='%23fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<title>Project Supervision — 监理库</title>
<style>"""
    + STYLE
    + """</style>
</head>
<body>
"""
    + _header("packs")
    + """
<main>
  <div class="page-head">
    <div>
      <h1 class="page-title">监理库</h1>
      <p class="page-sub">本页面管理检查内容：导入一次，可绑定到任意多个项目。</p>
    </div>
  </div>

  <p class="lib-lead" id="lib-map"><b>层级关系：</b>方法论（来源）、规则（最小单元，可复用）、规则包（绑定到项目的唯一单位）、项目，逐级构成。规则包与方法论分两个层级：<b>通用级</b>（任何项目均可绑定）与<b>项目级</b>（仅属于某个项目：检查的文件、运行的脚本均在该项目内，例如 my-app 的架构门禁；<b>其他项目不能勾选，也不能引用其规则</b>）。</p>
  <div class="lib-hier">
    <div class="hier-box">
      <div class="h-t">方法论 · 来源</div>
      <div class="h-d"><b>方法论：可导入的检查知识来源</b>，包含文档（门禁、红线）、可选检查程序、可选规则文件。方法论是导入来源，不是执行层。</div>
    </div>
    <div class="hier-arrow">导入<br>→ 产出</div>
    <div class="hier-box">
      <div class="h-t">规则 · 最小单元 · 可复用</div>
      <div class="h-d"><b>规则</b>是逐条检查项，实际执行的检查即由规则完成（检查方式：内置检查、运行命令、运行脚本、AI 审阅、提示词）。同一 id 可被多个规则包引用复用；「运行命令」类规则会在被绑定项目内执行一条命令，通常为该项目的专属配置（例如 my-app 的 tools/check.py）。</div>
    </div>
    <div class="hier-arrow">选规则<br>→ 打包</div>
    <div class="hier-box core">
      <div class="h-t">规则包 · 唯一绑定单位</div>
      <div class="h-d"><b>规则包：一组检查规则，绑定到项目的唯一单位</b>：规则可来自不同来源，可调严（升级为拦截或要求本人确认）。</div>
    </div>
    <div class="hier-arrow">绑定<br>→</div>
    <div class="hier-box">
      <div class="h-t">项目</div>
      <div class="h-d">项目仅绑定<b>规则包</b>：可绑定多个，全部生效；同一规则命中多个规则包时按最严格级别计算，不重复执行。</div>
    </div>
  </div>
  <p class="lib-note"><b>三种使用方式：</b>① 导入现成规则包，直接绑定项目；② 导入方法论，自动产出规则并打成规则包（在「规则包」页标记「来自方法论」），再绑定项目；③ 需要合并多个来源的规则，或将提醒升级为拦截，在「规则包」页点击「＋ 组合规则包」，挑选规则打成一包。方法论不直接绑定项目，实际绑定的是其生成的规则包；方法论页支持一键将其规则包绑定到项目并接入检查程序。</p>

  <div class="tabs">
    <button class="tab-btn on" data-tab="rulepacks">规则包</button>
    <button class="tab-btn" data-tab="methodologies">方法论</button>
  </div>

  <div class="tab-panel" id="tab-rulepacks">
    <div class="tab-explain"><b>规则包：一组检查规则，绑定到项目的唯一单位。</b>每条规则写明一种检查方式，例如文件命名、尺寸大小、禁用词、图片体积；检查时逐条对照，不达标即报出问题。
      <div class="ex">例如：《像素美术基础规范》要求素材名必须小写、单张图不超过 512×512、单张不超过 32KB、代码引用的素材必须存在。</div>
      <div class="meta" style="margin-top:6px"><b>编写方式：</b>可由人工编写，也可由 AI 助手按规范生成规则包（manifest 与好坏样例）后导入。需要合并多个规则包的规则，或将某条「提醒」升级为「拦截」，使用右上角<b>「＋ 组合规则包」</b>挑选规则打成一包（规则为引用复用，不复制，不引入其他概念）。</div></div>
    <section>
      <h2>导入规则包</h2>
      <div class="dropzone" id="rp-drop">将规则包 zip 拖拽至此，或点击选择文件（支持多选）
        <small>规则包可由作者导出，或由 AI 助手按规范生成后导入</small>
      </div>
      <input type="file" id="rp-files" accept=".zip" multiple hidden>
      <div class="row" style="margin-top:12px">
        <label class="inline"><input type="checkbox" id="trust-script"> 该规则包自带检查脚本：信任作者并允许运行</label>
      </div>
      <div id="rp-imp-msg"></div>
    </section>
    <section>
      <div class="row" style="align-items:center">
        <h2 style="margin:0">已导入的规则包</h2>
        <button class="primary" id="rp-compose" style="margin-left:auto">＋ 组合规则包</button>
        <button id="rp-export-all">全部导出（zip）</button>
      </div>
      <div class="meta" style="margin-top:-6px">「已验证」：自带好坏样例并试跑通过；「未验证」：未附带样例，其中的「拦截」按「提醒」处理。全部导出可用于备份或分享，在其他电脑导入即可恢复。</div>
      <div class="scope-tabs" id="rp-scope-tabs" role="tablist" aria-label="规则包层级">
        <button class="scope-tab on" data-scope="generic">通用级<span class="cnt" id="rp-cnt-generic"></span></button>
        <button class="scope-tab" data-scope="project">项目级<span class="cnt" id="rp-cnt-project"></span></button>
      </div>
      <div class="meta scope-note" id="rp-scope-note"></div>
      <div id="rp-list" class="lib-list"><span class="meta">正在加载</span></div>
    </section>
  </div>

  <div class="tab-panel" id="tab-methodologies" hidden>
    <div class="tab-explain"><b>方法论：可导入的检查知识来源</b>，包含三类内容：<b>① 文档</b>（门禁、红线、指南，为文字要求，<b>不自动逐条检查</b>）；<b>② 检查程序</b>（可选，scripts/ 下的脚本）；<b>③ 规则文件</b>（可选，rules/*.json / rulepack.json）。导入时：每个<b>检查程序</b>生成 <b>2 条规则</b>（「检查程序已接入项目」与「检查程序运行通过（运行命令）」）；规则文件原样成为规则，统一打入其生成的规则包 <code>&lt;id&gt;.gates</code>；门禁与红线仅写入《检查清单》，不作为自动检查项。<b>绑定方法论即绑定其生成的规则包，并将检查程序复制进项目且允许运行</b>。
      <div class="ex">例如：《导出卫生检查套件》含 2 条门禁文字与 1 个检查程序（scripts/check_export.py），导入后生成 1 个规则包、2 条规则（程序已接入、程序运行通过）；2 条门禁文字不自动检查。仅有文字、没有检查程序和规则文件的方法论只保存清单，不能绑定。</div>
      <div class="meta" style="margin-top:6px"><b>编写方式：</b>可由团队、领域专家或个人总结整套做法，也可由 AI 协助编写；将门禁表、规则文件、检查程序整理为 methodology.json（或 SKILL.md）后导入。<b>仅单个项目使用时无需编写方法论，直接编写规则包即可。</b></div></div>
    <section>
      <h2>导入方法论</h2>
      <div class="dropzone" id="m-drop">将方法论 zip 拖拽至此，或点击选择（支持多选）
        <small>他人整理的 Skill 文件夹、methodology.json 或 Markdown 表格，压缩为 zip 后即可导入</small>
      </div>
      <input type="file" id="m-files" accept=".zip" multiple hidden>
      <div class="row" style="margin-top:12px">
        <label>或填写本机路径（文件夹 / zip / 文件）<input type="text" id="m-path" style="width:330px" placeholder="examples/methodologies/export-kit"></label>
        <button class="primary" id="m-import-btn">导入方法论</button>
      </div>
      <div class="row">
        <label class="inline"><input type="checkbox" id="m-trust"> 信任其规则包自带的检查脚本（导入后将运行作者编写的脚本）</label>
        <label class="inline"><input type="checkbox" id="m-llm"> 同时生成 AI 审阅规则（可选，需先在设置页面配置模型）</label>
        <label class="inline"><input type="checkbox" id="m-extract"> 由 AI 从文字内容提取检查项草稿（可选）</label>
      </div>
      <div id="m-imp-msg"></div>
    </section>
    <section>
      <h2>已导入的方法论</h2>
      <div class="scope-tabs" id="m-scope-tabs" role="tablist" aria-label="方法论层级">
        <button class="scope-tab on" data-scope="generic">通用级<span class="cnt" id="m-cnt-generic"></span></button>
        <button class="scope-tab" data-scope="project">项目级<span class="cnt" id="m-cnt-project"></span></button>
      </div>
      <div class="meta scope-note" id="m-scope-note"></div>
      <div id="m-list" class="lib-list"><span class="meta">正在加载</span></div>
    </section>
  </div>

  <div class="modal" id="rp-modal" hidden>
    <div class="modal-box wide">
      <div class="row" style="align-items:center;margin-bottom:0"><h2 style="margin:0" id="rp-modal-title">规则包</h2><button id="rp-modal-close" style="margin-left:auto">关闭</button></div>
      <div class="meta" id="rp-modal-meta" style="margin:0"></div>
      <div id="rp-modal-body"></div>
    </div>
  </div>
  <div class="modal" id="m-modal" hidden>
    <div class="modal-box wide">
      <div class="row" style="align-items:center;margin-bottom:0"><h2 style="margin:0" id="m-modal-title">方法论</h2><button id="m-modal-close" style="margin-left:auto">关闭</button></div>
      <div class="meta" id="m-modal-meta" style="margin:0"></div>
      <div id="m-modal-body"></div>
    </div>
  </div>
  <div class="modal" id="compose-modal" hidden>
    <div class="modal-box wide">
      <div class="row" style="align-items:center;margin-bottom:0"><h2 style="margin:0" id="cm-title">组合规则包（选择规则打成一包）</h2><button id="cm-close" style="margin-left:auto">关闭</button></div>
      <div class="hint info" style="margin:0"><b>规则复用：</b>从以下规则中选择所需项，打成新规则包；被选中的规则仍为原规则（引用复用，不复制），同一规则可被多个规则包编入。需要加严时，在该行将级别改为「拦截」。<b>注意：</b>含「运行命令」的规则会在被绑定项目内执行脚本，通常为某项目专属（例如 my-app 的 tools/*.py）；仅通用规则（命名、禁用词、体积等）适合跨项目复用；<b>勾选「项目级」规则包的规则后，组合包自动归属该项目，只能绑定该项目</b>。</div>
      <div class="row"><label style="flex:1;min-width:220px">规则包名称（必填）<input type="text" id="cm-name" placeholder="例如：上线严格版"></label>
        <label style="flex:1;min-width:220px">说明（可选）<input type="text" id="cm-desc" placeholder="用于正式上线的更严格检查"></label></div>
      <label class="inline" style="margin:0"><input type="checkbox" id="cm-req"> 发布前验收时，「人工确认」项必须由本人确认后方可放行</label>
      <div id="cm-rules" class="cm-rules"><span class="meta">正在加载</span></div>
      <div class="row"><button class="primary big" id="cm-save">保存为规则包</button><span id="cm-msg" class="meta"></span></div>
    </div>
  </div>
  <div class="modal" id="bind-proj-modal" hidden>
    <div class="modal-box">
      <div class="row" style="align-items:center"><h2 style="margin:0" id="bp-title">选择绑定项目</h2><button id="bp-close" style="margin-left:auto">关闭</button></div>
      <div class="meta" id="bp-desc" style="margin:0"></div>
      <div id="bp-list" class="pick-list" style="margin-top:8px"></div>
      <div class="row"><button class="primary big" id="bp-save">保存绑定</button><span id="bp-msg"></span></div>
    </div>
  </div>
</main>
<script>
"""
    + COMMON_JS
    + """
function showTab(name) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("on", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach(p => { p.hidden = p.id !== "tab-" + name; });
}
document.querySelectorAll(".tab-btn").forEach(b => b.onclick = () => { showTab(b.dataset.tab); history.replaceState(null, "", "#" + b.dataset.tab); });
const hashTab = (location.hash || "").replace("#", "");
if (hashTab === "methodologies") showTab(hashTab); else if (hashTab === "strategies") showTab("rulepacks");

let PROJECTS = [];
let PACKS = [];
let METHS = [];
let RP_SCOPE = "generic";
let M_SCOPE = "generic";
function boundTo(kind, id) { return PROJECTS.filter(p => (p[kind] || []).includes(id)).map(p => p.id); }
function boundChips(kind, id, cls) {
  const ps = boundTo(kind, id);
  if (!ps.length) return `<span class="meta" style="margin:0">尚未绑定到项目</span>`;
  return ps.map(p => `<span class="tag-chip">${esc(p)}<button class="x ${cls}" data-id="${esc(id)}" data-project="${esc(p)}" title="解绑">✕</button></span>`).join("");
}
function hintEl(id, cls, text) { const el = document.getElementById(id); if (el) el.innerHTML = text ? `<div class="hint ${cls}">${text}</div>` : ""; }

async function refreshProjects() {
  const d = await api("GET", "/api/v1/projects");
  PROJECTS = d.projects || [];
}

// ---------------- 绑定到项目（多选，方法论 / 策略共用）----------------
let BIND_PROJ = null;
function openBindProj(kind, id) {
  const msgId = kind === "strategies" ? "st-msg" : "m-imp-msg";
  if (!PROJECTS.length) { hintEl(msgId, "warn", "尚未登记项目：请先前往「登记新项目」，再返回本页绑定。"); return; }
  const cur = new Set(boundTo(kind, id));
  BIND_PROJ = { kind, id, cur };
  const kindCn = kind === "strategies" ? "策略" : "方法论";
  const mObj = kind === "methodologies" ? (METHS.find(x => x.id === id) || {}) : {};
  const projOnly = mObj.scope === "project" ? (mObj.project || "") : null;
  document.getElementById("bp-title").textContent = `将${kindCn}《${id}》绑定到项目（可多选）`;
  document.getElementById("bp-desc").textContent = (kind === "strategies"
    ? "勾选即为这些项目绑定；取消勾选并保存即解绑。绑定后它作为独立检查通道生效。"
    : "勾选即为这些项目绑定，并自动将其自带的检查程序接入项目（同名文件不覆盖）；取消勾选并保存即解绑。")
    + (projOnly ? ` 该内容为项目级，仅属于项目 ${projOnly}：只能绑定该项目，其他项目不可勾选。` : "");
  document.getElementById("bp-list").innerHTML = PROJECTS.map(p => {
    const on = cur.has(p.id);
    const blocked = !!projOnly && p.id !== projOnly && !on;
    return `<label class="pick-card ${on ? "on" : ""}"><input type="checkbox" value="${esc(p.id)}" ${on ? "checked" : ""} ${blocked ? "disabled" : ""}>
      <span><span class="pk-name">${esc(p.name || p.id)}</span> <span class="pk-meta">${esc(p.id)}${p.path ? " · " + esc(p.path) : ""}${blocked ? " · 其他项目不可绑定（项目级）" : ""}</span></span></label>`;
  }).join("");
  document.querySelectorAll("#bp-list input").forEach(cb => cb.onchange = () => cb.closest(".pick-card").classList.toggle("on", cb.checked));
  document.getElementById("bp-msg").textContent = "";
  document.getElementById("bind-proj-modal").hidden = false;
}
document.getElementById("bp-close").onclick = () => { document.getElementById("bind-proj-modal").hidden = true; };
document.getElementById("bp-save").onclick = async () => {
  if (!BIND_PROJ) return;
  const { kind, id, cur } = BIND_PROJ;
  const sel = new Set([...document.querySelectorAll("#bp-list input:checked")].map(x => x.value));
  const add = [...sel].filter(x => !cur.has(x));
  const remove = [...cur].filter(x => !sel.has(x));
  if (!add.length && !remove.length) { document.getElementById("bp-msg").textContent = "无改动"; return; }
  const msgId = kind === "strategies" ? "st-msg" : "m-imp-msg";
  const kindCn = kind === "strategies" ? "策略" : "方法论";
  const fails = [];
  const progNotes = [];
  for (const pid of add) {
    const r = await api("POST", `/api/v1/projects/${encodeURIComponent(pid)}/${kind}`, { add: [id] });
    if (!r.ok) { fails.push(`${pid}：${r.error || "绑定失败"}`); continue; }
    if (kind === "methodologies") {
      const ap = await api("POST", "/api/v1/methodologies/apply", { id, project: pid });
      const progs = ((ap && ap.actions && ap.actions.programs) || []).map(x => x.install_to).join("、");
      if (progs) progNotes.push(`${pid}：${progs}`);
    }
  }
  for (const pid of remove) {
    const r = await api("POST", `/api/v1/projects/${encodeURIComponent(pid)}/${kind}`, { remove: [id] });
    if (!r.ok) fails.push(`${pid}：${r.error || "解绑失败"}`);
  }
  document.getElementById("bind-proj-modal").hidden = true;
  if (fails.length) {
    hintEl(msgId, "bad", "部分项目操作失败：" + esc(fails.join("；")));
  } else {
    const bits = [];
    if (add.length) bits.push("已绑定到 " + add.join("、"));
    if (remove.length) bits.push("已解绑 " + remove.join("、"));
    hintEl(msgId, "ok", `${kindCn}《${esc(id)}》` + bits.join("；") + (progNotes.length ? "；已接入程序：" + esc(progNotes.join("；")) : "") + "。");
  }
  await refreshAll();
};

// ---------------- 规则包 ----------------
async function uploadPacks(files) {
  const zips = files.filter(f => f.name.toLowerCase().endsWith(".zip"));
  if (!zips.length) { hintEl("rp-imp-msg", "warn", "请先选择 .zip 格式的规则包文件。"); return; }
  const trust = document.getElementById("trust-script").checked;
  const lines = [];
  let bad = 0;
  for (const f of zips) {
    try {
      const data = await api("POST", "/api/v1/rulepacks/import", { zip_base64: await fileToB64(f), trust_script: trust });
      if (data.ok) lines.push("已导入《" + (data.pack.name || data.pack.id) + "》： " + data.pack.rule_count + " 条规则" + (data.pack.verified ? "，已验证（样例试跑通过）" : "，未验证（拦截按提醒处理）"));
      else { bad++; lines.push("《" + f.name + "》不是有效的规则包 zip：" + (data.error || (data.errors || []).join("；") || "格式不对")); }
    } catch (e) { bad++; lines.push("《" + f.name + "》导入失败：" + e); }
  }
  hintEl("rp-imp-msg", bad ? "bad" : "ok", lines.map(esc).join("<br>"));
  await refreshAll();
}
const rpDrop = document.getElementById("rp-drop"), rpFiles = document.getElementById("rp-files");
rpDrop.onclick = () => rpFiles.click();
rpDrop.ondragover = (e) => { e.preventDefault(); rpDrop.classList.add("over"); };
rpDrop.ondragleave = () => rpDrop.classList.remove("over");
rpDrop.ondrop = (e) => { e.preventDefault(); rpDrop.classList.remove("over"); uploadPacks([...e.dataTransfer.files]); };
rpFiles.onchange = () => { uploadPacks([...rpFiles.files]); rpFiles.value = ""; };
document.getElementById("rp-export-all").onclick = () => { window.location.href = "/api/v1/rulepacks/export-all"; };
document.getElementById("rp-modal-close").onclick = () => { document.getElementById("rp-modal").hidden = true; };

function ruleCard(r) {
  const sev = r.severity || "warn";
  const advisory = (r.kind || "builtin") === "llm";
  const label = sevLabel(sev, advisory, null);
  const cls = sevCls(sev, advisory, null);
  const raw = { id: r.id, kind: r.kind || "builtin", severity: sev, when: r.when || null, check: r.check || null };
  return `<div class="rule-card sev-${esc(cls)}">
    <div class="rc-head"><span class="pill ${cls}">${esc(label)}</span> ${esc(r.title || r.message || r.id)}</div>
    <div class="rc-line"><b>检查内容：</b>${esc(describeCheck(r))}</div>
    <div class="rc-line"><b>适用文件：</b>${esc(describeWhen(r.when))}</div>
    ${r.message && r.message !== r.title ? `<div class="rc-line">${esc(r.message)}</div>` : ""}
    ${r.fix ? `<div class="rc-fix">修复方法：${esc(r.fix)}</div>` : ""}
    <details class="tech"><summary>技术细节（规则编号 ${esc(r.id)} · 原始参数）</summary><pre>${esc(JSON.stringify(raw, null, 2))}</pre></details>
  </div>`;
}
async function showPackDetail(id) {
  const data = await api("GET", "/api/v1/rulepacks/" + encodeURIComponent(id));
  if (!data.ok) { hintEl("rp-imp-msg", "bad", esc(data.error || "读取失败")); return; }
  const p = data.pack || {}, m = data.manifest || {};
  document.getElementById("rp-modal-title").textContent = m.name || p.name || id;
  const rules = m.rules || [];
  const pkRow = PACKS.find(x => x.id === id) || {};
  const inUse = new Set((pkRow.used_by || []).map(u => u.project)).size || boundTo("rulepacks", id).length;
  const author = String(m.author || "");
  const authTxt = author === "compose" ? "组合包（规则复用） · " : (author.startsWith("methodology:") ? `来自方法论《${author.slice("methodology:".length)}》 · ` : (author ? "作者 " + author + " · " : ""));
  const scopeProj = p.project || m.project || "";
  const isScoped = (p.scope || m.scope) === "project";
  const scopeTxt = isScoped ? `项目级 · 仅属于 ${scopeProj}` : "通用级";
  document.getElementById("rp-modal-meta").textContent = `${scopeTxt} · v${p.version} · ${authTxt}${p.verified ? "已验证（样例试跑通过）" : "未验证"} · ${rules.length} 条规则 · 在 ${inUse} 个项目中生效`;
  const scopeNote = isScoped
    ? `<div class="hint warn" style="margin:8px 0">该规则包为<b>项目级</b>：仅属于项目 <b>${esc(scopeProj)}</b>，其他项目不能绑定它，也不能引用其规则；使用其规则创建的组合规则包同样仅归属该项目。</div>` : "";
  const srcNote = author.startsWith("methodology:")
    ? `<div class="hint info" style="margin:8px 0">该规则包在导入方法论时自动生成：每个<b>检查程序</b>生成 2 条规则（已接入项目、运行通过），规则文件原样成为规则；方法论中的门禁与红线为文字要求，仅写入 CHECKLIST，不在本包内。</div>` : "";
  const compNote = author === "compose"
    ? `<div class="hint info" style="margin:8px 0">组合规则包：以下每条规则均来自其他规则包（引用复用，非复制副本）；标记「来自」的为其原规则包；原规则包更新后，本包内规则随之使用新内容。</div>` : "";
  const cmdCount = rules.filter(r => r && r.kind === "command").length;
  const pathLine = `<div class="lib-path" style="margin:2px 0 8px">安装位置（全路径）：${esc(p.install_path || "")}</div>`;
  const cmdNote = cmdCount > 0
    ? (author.startsWith("methodology:")
      ? `<div class="hint info" style="margin:8px 0">该规则包含 ${cmdCount} 条「运行命令」规则：执行<b>方法论自带的检查程序</b>。每个检查程序生成 2 条规则（已接入项目、运行通过）；绑定方法论时由平台将程序复制进项目 <code>scripts/</code> 并加入命令白名单；退出码 0 为通过。</div>`
      : `<div class="hint warn" style="margin:8px 0">该规则包含 ${cmdCount} 条「运行命令」规则：将在<b>被绑定项目的目录</b>内执行命令（例如 <code>python3 tools/check_docs.py</code>）。此类规则依赖项目内实际存在对应命令或脚本，通常为<b>项目专属</b>；绑定到其他项目时可能无法执行。</div>`) : "";
  document.getElementById("rp-modal-body").innerHTML = `
    <p>${esc(m.description || "该规则包未提供说明。")}</p>
    ${pathLine}
    <div class="meta" style="margin:0 0 8px">规则包按整包绑定或解绑，不拆分单条。调整级别：使用「＋ 组合规则包」选择规则时将某条改为「拦截」。修改规则内容：导出 zip 修改后重新导入，或由 AI 助手通过规则包工具修改。</div>
    ${srcNote}${compNote}${cmdNote}${scopeNote}
    <div class="hint info" style="margin:8px 0">拦截：不合格不可交付；提醒：仅提示；人工确认：需本人复核确认；仅参考：AI 建议，不拦截</div>
    ${rules.map(r => ruleCard(r) + ((r && r._src && r._src.pack) ? "" : "")).join("") || `<div class="meta">该规则包无可读取的规则清单。</div>`}`;
  document.getElementById("rp-modal").hidden = false;
}
function renderRulepacks() {
  const projNameOf = (p) => p.project_name || ((PROJECTS.find(x => x.id === p.project) || {}).name || p.project || "");
  const card = (p) => {
    const direct = boundTo("rulepacks", p.id);
    const used = p.used_by || [];
    const via = used.filter(u => u.via !== "direct");
    const viaOnlyProjects = [...new Set(via.map(u => u.project))].filter(x => !direct.includes(x));
    const countTxt = `已绑定 ${direct.length} 个项目` + (viaOnlyProjects.length ? ` · 经方法论用于 ${viaOnlyProjects.length} 个项目` : "");
    const viaChips = via.map(u => `<span class="tag-chip" title="绑定方法论时，其规则包一并绑定到项目">${esc(u.project)} · 经方法论《${esc(u.via_id)}》</span>`).join("");
    const auth = String(p.author || "");
    const badges = [];
    if (p.scope === "project") badges.push(`<span class="pill yellow">项目级 · 仅属于 ${esc(projNameOf(p))}</span>`);
    else badges.push('<span class="pill blue">通用级</span>');
    if (p.composed) badges.push('<span class="pill blue">组合包 · 规则复用</span>');
    if (auth.startsWith("methodology:")) badges.push(`<span class="pill blue">来自方法论《${esc(auth.slice("methodology:".length))}》</span>`);
    if (!p.composed && auth && !auth.startsWith("methodology:")) badges.push(`<span class="pk-meta">作者 ${esc(auth)}</span>`);
    if ((p.command_count || 0) > 0) {
      if (auth.startsWith("methodology:")) badges.push('<span class="pill gray" title="来自方法论的检查程序：导入时每个检查程序生成 2 条规则（已接入项目、运行通过）">来自检查程序 ' + p.command_count + ' 个</span>');
      else badges.push('<span class="pill yellow">含运行命令 ' + p.command_count + ' 条</span>');
    }
    return `<div class="lib-row">
      <div class="lib-main">
        <div class="lib-name">${esc(p.name || p.id)} <span class="pk-meta">${esc(p.id)} · v${esc(p.version)}</span></div>
        <div class="lib-desc">${esc(p.description || "（该规则包未提供说明）")}</div>
        <div class="lib-meta"><span>${p.rule_count} 条规则</span><span class="pill ${p.verified ? "green" : "yellow"}">${p.verified ? "已验证" : "未验证"}</span>${badges.join(" ")}<span>${countTxt}</span></div>
        <div class="lib-path">位置：${esc(p.install_path || "")}</div>
        ${(direct.length || via.length) ? `<div class="lib-bound">${direct.length ? boundChips("rulepacks", p.id, "r-detach") : ""}${viaChips}</div>` : ""}
      </div>
      <div class="lib-actions">
        <button class="rp-detail" data-id="${esc(p.id)}">查看规则</button>
        <button class="rp-export" data-id="${esc(p.id)}">导出 zip</button>
        <button class="rp-rm danger" data-id="${esc(p.id)}">删除</button>
      </div>
    </div>`;
  };
  const generic = PACKS.filter(p => p.scope !== "project");
  const project = PACKS.filter(p => p.scope === "project");
  const cntG = document.getElementById("rp-cnt-generic"), cntP = document.getElementById("rp-cnt-project");
  if (cntG) cntG.textContent = generic.length;
  if (cntP) cntP.textContent = project.length;
  document.querySelectorAll("#rp-scope-tabs .scope-tab").forEach(b => b.classList.toggle("on", b.dataset.scope === RP_SCOPE));
  const noteEl = document.getElementById("rp-scope-note");
  if (noteEl) noteEl.textContent = RP_SCOPE === "project"
    ? "仅属于某个项目：其他项目不能勾选，也不能引用其规则（例如 my-app 的架构门禁）。"
    : "任何项目均可绑定。";
  const cur = RP_SCOPE === "project" ? project : generic;
  const empty = RP_SCOPE === "project"
    ? `<div class="hint info" style="margin:0">暂无项目级规则包。仅属于某个项目的规则包（检查的文件、运行的脚本均在该项目内，例如 my-app 的架构门禁）显示于此；其他项目不能勾选，也不能引用其规则。</div>`
    : `<div class="hint info" style="margin:0">暂无通用级规则包。将作者提供的 zip 拖拽至上方区域导入，或先在看板点击「生成示例项目」查看示例。</div>`;
  document.getElementById("rp-list").innerHTML = cur.map(card).join("") || empty;
  document.querySelectorAll(".rp-detail").forEach(b => b.onclick = () => showPackDetail(b.dataset.id));
  document.querySelectorAll(".rp-export").forEach(b => b.onclick = () => { location.href = "/api/v1/rulepacks/" + encodeURIComponent(b.dataset.id) + "/export"; });
  document.querySelectorAll(".rp-rm").forEach(b => b.onclick = async () => {
    const p = PACKS.find(x => x.id === b.dataset.id) || { id: b.dataset.id };
    const bound = boundTo("rulepacks", p.id);
    const ok = await uiConfirm({
      title: `删除规则包《${p.name || p.id}》`,
      lines: ["删除后不可恢复；如需再次使用，须重新导入 zip（如有导出备份可重新导入）。",
              bound.length ? `已绑定该规则包的项目：${bound.join("、")}；删除后一并解绑，这些项目不再执行该套检查。` : "当前没有项目绑定它。",
              "不会修改项目文件内的任何内容。"],
      okText: "删除", danger: true,
    });
    if (!ok) return;
    const data = await api("DELETE", `/api/v1/rulepacks/${encodeURIComponent(p.id)}`);
    if (!data.ok) { hintEl("rp-imp-msg", "bad", esc(data.error || "删除失败")); return; }
    hintEl("rp-imp-msg", "ok", `已删除规则包《${esc(p.name || p.id)}》。`);
    await refreshAll();
  });
}

// ---------------- 方法论 ----------------
function renderMethodologies() {
  const projNameOf = (m) => m.project_name || ((PROJECTS.find(x => x.id === m.project) || {}).name || m.project || "");
  const card = (m) => {
    const bindable = (m.rulepacks || []).length > 0;
    const guidanceOnly = !bindable && !(m.gate_count || 0) && !(m.program_count || 0);
    const scBadge = m.scope === "project"
      ? `<span class="pill yellow">项目级 · 仅属于 ${esc(projNameOf(m))}</span>`
      : `<span class="pill blue">通用级</span>`;
    return `<div class="lib-row">
      <div class="lib-main">
        <div class="lib-name">${esc(m.name || m.id)} <span class="pk-meta">${esc(m.id)} · v${esc(m.version)}</span></div>
        <div class="lib-desc">${esc(m.description || "（未提供说明）")}</div>
        <div class="lib-meta">${scBadge}${guidanceOnly
          ? `<span class="pill blue">指导型 · 非门禁</span><span>供开发者与 AI 参考的操作指南，AI 按主题取用</span>`
          : `<span>自动检查：${m.program_count} 个检查程序</span><span>文字要求：${m.gate_count} 条门禁、${m.redline_count || 0} 条红线</span>${bindable ? `<span>生成规则包 ${esc((m.rulepacks || []).join("、"))}</span>` : `<span class="pill yellow">只有清单，不能绑定</span>`}`}</div>
        <div class="lib-bound">${boundChips("methodologies", m.id, "m-detach")}</div>
        ${(m.rulepack_used_by || []).length ? `<div class="meta" style="margin:4px 0 0">其生成的规则包正在使用：${(m.rulepack_used_by || []).map(u => u.via === "strategy" ? `${esc(u.project)}（经策略《${esc(u.via_name || u.via_id)}》）` : (u.via === "methodology" ? `${esc(u.project)}（已绑定该方法论）` : esc(u.project))).join("、")}</div>` : ""}
      </div>
      <div class="lib-actions">
        <button class="m-show" data-id="${esc(m.id)}">查看详情</button>
        <button class="m-bind ${bindable ? "primary" : ""}" data-id="${esc(m.id)}" ${bindable ? "" : "disabled"} title="${bindable ? "可多选项目一次完成绑定；已绑定的项目自动勾选" : (guidanceOnly ? "指导型方法论（非检查门禁）：无需绑定，AI 通过 supervision_guidance 按主题取用" : "只有清单、没有可检查规则，不能绑定")}">绑定到项目</button>
        <button class="m-rm danger" data-id="${esc(m.id)}">删除</button>
      </div>
    </div>`;
  };
  const generic = METHS.filter(m => m.scope !== "project");
  const project = METHS.filter(m => m.scope === "project");
  const cntG = document.getElementById("m-cnt-generic"), cntP = document.getElementById("m-cnt-project");
  if (cntG) cntG.textContent = generic.length;
  if (cntP) cntP.textContent = project.length;
  document.querySelectorAll("#m-scope-tabs .scope-tab").forEach(b => b.classList.toggle("on", b.dataset.scope === M_SCOPE));
  const noteEl = document.getElementById("m-scope-note");
  if (noteEl) noteEl.textContent = M_SCOPE === "project"
    ? "仅属于某个项目：其他项目不能绑定，也不能引用其规则。"
    : "任何项目均可绑定。";
  const cur = M_SCOPE === "project" ? project : generic;
  const empty = M_SCOPE === "project"
    ? `<div class="hint info" style="margin:0">暂无项目级方法论。仅属于某个项目的方法论（例如 my-app 的架构方法论）显示于此；其他项目不能绑定。</div>`
    : `<div class="hint info" style="margin:0">暂无通用级方法论。将方法论 zip 拖拽至上方区域导入。</div>`;
  document.getElementById("m-list").innerHTML = cur.map(card).join("") || empty;
  document.querySelectorAll(".m-bind").forEach(btn => btn.onclick = () => openBindProj("methodologies", btn.dataset.id));
  document.querySelectorAll(".m-show").forEach(btn => btn.onclick = () => showMethodology(btn.dataset.id));
  document.querySelectorAll(".m-rm").forEach(btn => btn.onclick = async () => {
    const m = METHS.find(x => x.id === btn.dataset.id) || { id: btn.dataset.id };
    const bound = boundTo("methodologies", m.id);
    const ok = await uiConfirm({
      title: `删除方法论《${m.name || m.id}》`,
      lines: ["删除后不可恢复；如需再次使用，须重新导入原始文件。",
              bound.length ? `已绑定该方法论的项目：${bound.join("、")}；删除后自动解绑，不再按该方法论检查。` : "当前没有项目绑定它。",
              "其生成的规则包（" + ((m.rulepacks || []).join("、") || "无") + "）一并删除；已复制到项目内的检查脚本文件保留。"],
      okText: "删除", danger: true,
    });
    if (!ok) return;
    const data = await api("POST", "/api/v1/methodologies/remove", { id: m.id });
    if (!data.ok) { hintEl("m-imp-msg", "bad", "删除失败：" + esc(data.error || "未知原因")); return; }
    hintEl("m-imp-msg", "ok", `已删除方法论《${esc(m.name || m.id)}》` + ((data.unbound_from || []).length ? "，并自动从项目解绑：" + esc((data.unbound_from || []).join("、")) : "") + "。");
    await refreshAll();
  });
}
async function showMethodology(id) {
  const data = await api("GET", "/api/v1/methodologies/" + encodeURIComponent(id));
  if (!data.ok) { hintEl("m-imp-msg", "bad", esc(data.error || "读取失败")); return; }
  const d = data.methodology || {}, meta = data.meta || {};
  document.getElementById("m-modal-title").textContent = d.name || id;
  const mScoped = (meta.scope || d.scope) === "project";
  const mProj = meta.project || d.project || "";
  const mScopeNote = mScoped ? `<div class="hint warn" style="margin:8px 0">该方法论为<b>项目级</b>：仅属于项目 <b>${esc(mProj)}</b>，其他项目不能绑定，也不能引用其规则。</div>` : "";
  const dIsGuidance = !(d.gates || []).length && !(d.programs || []).length;
  const guidanceNote = dIsGuidance
    ? `<div class="hint info" style="margin:8px 0"><b>指导型方法论</b>（非检查门禁）：提供操作指南。AI 可通过 <code>supervision_guidance</code> 按主题取用（如 query: "RPG"），或运行 <code>supervision guide --id ${esc(id)}</code> 查看全文；不拦截、不产生问题。共 ${(d.docs || []).length} 篇文档。</div>`
    : "";
  document.getElementById("m-modal-meta").textContent = `${mScoped ? "项目级 · 仅属于 " + mProj : "通用级"} · 方法论 · v${meta.version || d.version || ""} · 自动检查：${(d.programs || []).length} 个检查程序 · 文字要求：${(d.gates || []).length} 条门禁、${(d.redlines || []).length} 条红线`;
  const gates = (d.gates || []).map(g => `<div class="rule-card sev-gray"><div class="rc-head"><span class="pill ${String(g.type || "").toLowerCase() === "block" ? "red" : "yellow"}">${esc(g.type || "门禁")}</span> ${esc(g.name || g.id)} <span class="pk-meta">${esc(g.id)}</span></div>
      ${g.checker ? `<div class="rc-line"><b>检查方式：</b>${esc(g.checker)}</div>` : ""}${g.fix ? `<div class="rc-fix">修复方法：${esc(g.fix)}</div>` : ""}</div>`).join("") || `<div class="meta">该方法论未列出文字门禁。</div>`;
  const progs = (d.programs || []).map(p => `<div class="rule-card sev-gray"><div class="rc-head">检查程序 ${esc(p.name)}</div>
      <div class="rc-line">导入时生成 2 条规则：「检查程序已接入项目」与「检查程序运行通过（运行命令 <code>${esc((p.run || []).join(" "))}</code>）」</div>
      <div class="rc-line">绑定到项目时，将程序复制到 <code>${esc(p.install_to)}</code> 并允许运行（同名文件不覆盖）。</div></div>`).join("") || `<div class="meta">未附带检查程序，仅有文字门禁与红线，不能自动检查。</div>`;
  const reds = (d.redlines || []).map(r => `<li><b>${esc(r.id)}</b> ${esc(r.text || "")}${r.why ? "；" + esc(r.why) : ""}</li>`).join("");
  document.getElementById("m-modal-body").innerHTML = `
    <p>${esc(d.description || "（未提供说明）")}</p>
    ${mScopeNote}
    ${guidanceNote}
    <h3>门禁（文字要求，不自动逐条检查）</h3>
    <div class="hint info" style="margin:6px 0">门禁与红线为方法论作者编写的标准清单，供开发者与 AI 对照使用，<b>不逐条自动检查</b>。实际自动检查的仅有：<b>检查程序</b>（每个生成 2 条规则：已接入项目、运行通过）与规则文件；两者统一打入生成的规则包 <code>&lt;id&gt;.gates</code>，绑定方法论时自动生效。</div>
    ${gates}
    <h3>检查程序（自动检查）</h3>${progs}
    ${reds ? `<h3>红线（严重违纪）</h3><ul style="margin:4px 0;padding-left:20px;font-size:15px">${reds}</ul>` : ""}
    <details class="tech"><summary>技术细节（原始信息）</summary><pre>${esc(JSON.stringify(d, null, 2))}</pre></details>`;
  document.getElementById("m-modal").hidden = false;
}
function renderMethImportResult(data, fallbackName) {
  if (data.ok) {
    const m = data.methodology || {};
    const extra = (m.rulepacks || []).length ? `生成 ${m.rulepacks.length} 个规则包` : ((m.gate_count || 0) === 0 ? "指导型方法论（供 AI 参考的指南，无需绑定）" : "只有清单、没有可自动检查的规则（不能绑定）");
    return { cls: "ok", text: `已导入方法论《${esc(m.name || m.id || fallbackName)}》：${esc(extra)}${m.program_count ? `，附带 ${m.program_count} 个检查程序` : ""}。` };
  }
  return { cls: "bad", text: `导入失败：${esc(data.error || (data.errors || []).join("；") || "文件格式不对")}` };
}
async function uploadMeths(files) {
  const zips = files.filter(f => f.name.toLowerCase().endsWith(".zip"));
  if (!zips.length) { hintEl("m-imp-msg", "warn", "请先选择 .zip 格式的方法论文件。"); return; }
  const lines = []; let bad = 0;
  for (const f of zips) {
    try {
      const data = await api("POST", "/api/v1/methodologies/import", {
        zip_base64: await fileToB64(f),
        with_llm_review: document.getElementById("m-llm").checked,
        trust_script: document.getElementById("m-trust").checked,
      });
      const r = renderMethImportResult(data, f.name);
      if (r.cls === "bad") bad++;
      lines.push(`《${esc(f.name)}》` + r.text);
    } catch (e) { bad++; lines.push(`《${esc(f.name)}》导入失败：${e}`); }
  }
  hintEl("m-imp-msg", bad ? "bad" : "ok", lines.join("<br>"));
  await refreshAll();
}
const mDrop = document.getElementById("m-drop"), mFiles = document.getElementById("m-files");
mDrop.onclick = () => mFiles.click();
mDrop.ondragover = (e) => { e.preventDefault(); mDrop.classList.add("over"); };
mDrop.ondragleave = () => mDrop.classList.remove("over");
mDrop.ondrop = (e) => { e.preventDefault(); mDrop.classList.remove("over"); uploadMeths([...e.dataTransfer.files]); };
mFiles.onchange = () => { uploadMeths([...mFiles.files]); mFiles.value = ""; };
document.getElementById("m-import-btn").onclick = async () => {
  const path = document.getElementById("m-path").value.trim();
  if (!path) { hintEl("m-imp-msg", "warn", "请先选择 zip 文件，或填写方法论所在的文件夹、zip 或文件路径。"); document.getElementById("m-path").focus(); return; }
  const data = await api("POST", "/api/v1/methodologies/import", {
    path,
    with_llm_review: document.getElementById("m-llm").checked,
    extract_llm: document.getElementById("m-extract").checked,
    trust_script: document.getElementById("m-trust").checked,
  });
  const r = renderMethImportResult(data, path);
  hintEl("m-imp-msg", r.cls, r.text);
  if (data.ok) { document.getElementById("m-path").value = ""; await refreshAll(); }
};
document.getElementById("m-modal-close").onclick = () => { document.getElementById("m-modal").hidden = true; };

// ---------------- 组合规则包（选择规则打成一包；规则复用） ----------------
async function openCompose() {
  const msg = document.getElementById("cm-msg");
  document.getElementById("cm-name").value = "";
  document.getElementById("cm-desc").value = "";
  document.getElementById("cm-req").checked = false;
  msg.className = "meta"; msg.textContent = "";
  const box = document.getElementById("cm-rules");
  box.innerHTML = `<span class="meta">正在加载</span>`;
  document.getElementById("compose-modal").hidden = false;
  const rpD = await api("GET", "/api/v1/rulepacks");
  const packs = rpD.packs || [];
  const byId = {};
  packs.forEach(p => { byId[p.id] = p; });
  const groups = {};
  const seen = new Set();
  for (const p of packs) {
    if (p.composed) continue;  // 组合包的规则都来自别的包，去重后不重复列
    const d = await api("GET", "/api/v1/rulepacks/" + encodeURIComponent(p.id));
    const rules = (d && d.manifest && d.manifest.rules) || [];
    for (const r of rules) {
      if (!r || !r.id || r.ref || seen.has(r.id)) continue;
      seen.add(r.id);
      (groups[p.id] = groups[p.id] || []).push(r);
    }
  }
  const gIds = Object.keys(groups).sort((a, b) => (byId[a].scope === "project" ? 1 : 0) - (byId[b].scope === "project" ? 1 : 0));
  box.innerHTML = gIds.map(pid => {
    const g = groups[pid];
    const gp = byId[pid] || {};
    const gSc = gp.scope === "project" ? ` <span class="pill yellow">项目级 · 仅属于 ${esc(gp.project_name || gp.project || "")}</span> <span class="meta">勾选其规则后，组合包仅归属该项目</span>` : "";
    return `<div class="cm-group"><div class="cm-pack">规则包《${esc(gp.name || pid)}》（${esc(pid)}）· ${g.length} 条规则${gSc}</div>` + g.map(r => {
      const sev = r.severity || "warn";
      const opts = ["", "block", "warn", "review"].map(v => `<option value="${v}">${v === "" ? "默认级别（" + esc(sevLabel(sev, false, null)) + "）" : "改为「" + esc(sevLabel(v, false, null)) + "」"}</option>`).join("");
      const kind = r.kind || "builtin";
      const kindTxt = kind === "command" ? " · 运行命令" : (kind === "script" ? " · 运行脚本" : (kind === "llm" ? " · AI 审阅" : ""));
      return `<label class="cm-row"><input type="checkbox" class="cm-pick" value="${esc(r.id)}"><span class="cm-title">${esc(r.title || r.message || r.id)}<span class="cm-src">${esc(r.id)}${esc(kindTxt)}</span></span><select class="cm-sev" title="该规则在本规则包中的级别">${opts}</select></label>`;
    }).join("") + `</div>`;
  }).join("") || `<span class="meta">暂无可用规则：请先在「规则包」页导入规则包，或在「方法论」页导入方法论。</span>`;
}
document.getElementById("rp-compose").onclick = () => openCompose();
document.getElementById("cm-close").onclick = () => { document.getElementById("compose-modal").hidden = true; };
document.getElementById("cm-save").onclick = async () => {
  const msg = document.getElementById("cm-msg");
  const name = document.getElementById("cm-name").value.trim();
  const picks = [...document.querySelectorAll("#cm-rules .cm-pick:checked")];
  if (!name) { msg.className = "hint warn"; msg.textContent = "请填写规则包名称。"; return; }
  if (!picks.length) { msg.className = "hint warn"; msg.textContent = "请至少勾选一条规则；可合并多个来源的规则。"; return; }
  const items = picks.map(cb => {
    const sev = cb.closest(".cm-row").querySelector(".cm-sev").value;
    return sev ? { ref: cb.value, severity: sev } : { ref: cb.value };
  });
  msg.className = "meta"; msg.textContent = "正在保存";
  const r = await api("POST", "/api/v1/rulepacks/compose", {
    name, description: document.getElementById("cm-desc").value.trim(),
    rules: items, require_review: document.getElementById("cm-req").checked,
  });
  if (!r.ok) { msg.className = "hint bad"; msg.textContent = "保存失败：" + (r.error || (r.errors || []).join("；") || "未知原因"); return; }
  document.getElementById("compose-modal").hidden = true;
  hintEl("rp-imp-msg", "ok", `已创建组合规则包《${esc(name)}》：${items.length} 条规则。可在「项目详情 → 绑定检查内容」中绑定。`);
  await refreshAll();
};

// ---------------- 解绑（✕ 按钮，事件委托） ----------------
document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".r-detach, .m-detach, .st-detach");
  if (!btn) return;
  const kind = btn.classList.contains("r-detach") ? "rulepacks" : (btn.classList.contains("m-detach") ? "methodologies" : "strategies");
  const names = { rulepacks: "规则包", methodologies: "方法论", strategies: "策略" };
  const ok = await uiConfirm({
    title: `解绑「${btn.dataset.id}」`,
    lines: [`仅从项目《${btn.dataset.project}》取消绑定该${names[kind]}；其仍保留在监理库中，可随时重新绑定。`, "后续检查不再包含它（历史报告保留）。",
            kind === "methodologies" ? "已复制到项目内的检查脚本文件不会被删除。" : "不会修改项目内的任何文件。"],
    okText: "解绑",
  });
  if (!ok) return;
  const r = await api("POST", `/api/v1/projects/${encodeURIComponent(btn.dataset.project)}/${kind}`, { remove: [btn.dataset.id] });
  if (!r.ok) { hintEl("rp-imp-msg", "bad", "解绑失败：" + esc(r.error || "")); return; }
  await refreshAll();
});

async function refreshAll() {
  const [rpD, mD] = await Promise.all([api("GET", "/api/v1/rulepacks"), api("GET", "/api/v1/methodologies")]);
  PACKS = rpD.packs || [];
  METHS = mD.methodologies || [];
  await refreshProjects();
  renderRulepacks();
  renderMethodologies();
}
document.querySelectorAll("#rp-scope-tabs .scope-tab").forEach(b => b.onclick = () => { RP_SCOPE = b.dataset.scope; renderRulepacks(); });
document.querySelectorAll("#m-scope-tabs .scope-tab").forEach(b => b.onclick = () => { M_SCOPE = b.dataset.scope; renderMethodologies(); });
initHeader();
refreshAll();
</script>
</body>
</html>
"""
)


SETTINGS_HTML = (
    """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%233b5bdb'/%3E%3Cpath d='M7 12.5l3 3 7-7' fill='none' stroke='%23fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<title>Project Supervision — 设置</title>
<style>"""
    + STYLE
    + """</style>
</head>
<body>
"""
    + _header("settings")
    + """
<main>
  <div class="page-head">
    <div>
      <h1 class="page-title">设置</h1>
      <p class="page-sub">全部配置项均为可选：不配置也可使用平台的完整功能。</p>
    </div>
  </div>

  <section id="sec-mcp">
    <h2>AI 助手接入（MCP）</h2>
    <p class="sec-desc"><b>MCP：</b>AI 助手（Qoder / Claude Code 等对话客户端）直接调用本平台的通道。配置后，在对话框中提出「检查项目」「能否交付」等需求，AI 即自行完成登记、检查与修复，无需操作页面；接通后 AI 会先分析项目，<b>主动建议建立哪些监理门禁规则（并说明是「通用级」还是「项目级」）</b>。未配置时其他功能照常使用。</p>
    <div id="mcp-status-line" class="meta" style="margin-top:0">正在检查</div>
    <div class="ai-box">
      <div class="step" style="margin-bottom:10px">
        <div class="t">步骤 1 · 让 AI 助手接入本平台（一次性配置）</div>
        <div class="meta" style="margin:0">复制下方配置，粘贴到 AI 客户端（Qoder / Claude Code / Cursor 等）并重启；或将本仓库根目录交给 AI 工具（仓库自带 supervision Skill）。</div>
        <div class="row" style="margin:6px 0 0">
          <select id="mcp-client"><option value="generic">通用（Claude Desktop / Cursor / Qoder）</option><option value="vscode">VS Code</option></select>
          <button id="mcp-copy">复制配置</button>
          <span id="mcp-msg"></span>
        </div>
        <pre id="mcp-text" style="margin:8px 0 0">正在加载</pre>
      </div>
      <div class="step">
        <div class="t">步骤 2 · 将下方文本发送给 AI 助手，由其完成全部配置</div>
        <div class="meta" style="margin:0">流程说明：登记项目；主动建议应建立的监理门禁规则（每条说明检查内容与级别，区分「通用级」「项目级」，经确认后绑定）；执行检查，并以通俗语言说明问题与修复方法；最后进行「发布前验收」。全程无需点击页面或输入命令；豁免与人工确认均需先征得用户同意。每次修改文件后均须先完成检查再继续。</div>
        <textarea id="ai-prompt" rows="6" readonly spellcheck="false" style="margin-top:6px">请用 Project Supervision 给这个项目做监理：先登记项目 <在此粘贴项目路径>；再分析项目情况，主动建议应建立哪些监理门禁规则（通用级规则包 / 方法论，或为该项目建立项目级规则），每条说明检查内容、拦截还是提醒、属于「通用级」还是「项目级」，我确认后你再绑定；写操作会先挂起，待我在看板顶部确认条点击「允许」后由平台直接执行并记录结果，无需重试。再用 supervision_agent_hooks {action: "install", scope: "global"} 为当前 AI 平台安装自动监理钩子（平台自动取调用方自己），并告知是否仍需在 /hooks 面板确认（其他 AI 平台由我在看板「设置 → 自动监理」中勾选安装）。此后每次修改文件后先调用 supervision_check 检查，存在拦截项时按每条 fix 修复至清零再继续；最后执行一次「发布前验收」，告知当前能否交付。</textarea>
        <div class="row" style="margin-top:8px">
          <button id="ai-copy" class="primary">复制给 AI 助手</button>
          <span id="ai-msg"></span>
        </div>
      </div>
    </div>
  </section>

  <section id="sec-auto">
    <h2>自动监理（AI 修改文件后自动检查）</h2>
    <div class="hint info">仅靠手动检查无法保证持续监理。以下三条自动通道任一开启即可自动运行：<b>① 看板 / 后台常驻</b>：监听文件，修改后数秒内自动重新检查；<b>② Agent 钩子（最强通道）</b>：AI 每次修改文件后、以及拟结束回复时自动运行检查，拦截问题直接回传给 AI 修复，未修复完成不会结束；支持 Qoder CN / Claude Code / WorkBuddy·CodeBuddy / Trae / Codex（按本机安装情况自动识别）；<b>③ MCP 自动刷新</b>：AI 查询状态时先自动补检一遍。</div>
    <div id="auto-status-line" class="meta" style="margin-top:0">正在检查</div>
    <div class="row" style="margin-top:8px">
      <button class="primary" id="auto-install-all">为所有项目安装 Agent 钩子</button>
      <button id="auto-uninstall-all">删除已安装的钩子</button>
      <span id="auto-msg"></span>
    </div>
    <div id="auto-targets" class="meta" style="margin-bottom:0"></div>
    <div class="step" style="margin-top:12px">
      <div class="t">由 AI 自行安装（复制下方文本发送给 AI 助手）</div>
      <div class="meta" style="margin:0">无需点击按钮或输入命令：AI 会自行调用 <code>supervision_agent_hooks</code> 安装本机所有 Agent 的钩子，并说明剩余确认步骤。</div>
      <textarea id="auto-prompt" rows="5" readonly spellcheck="false" style="margin-top:6px">请用 Project Supervision 的 supervision_agent_hooks 为当前 AI 平台安装自动监理钩子：先调用 {"action": "install", "scope": "global"}（默认只装调用你所在平台自身的钩子），再调用 {"action": "status"} 核对；最后用通俗语言告知：是否安装成功、是否仍需我在 /hooks 面板确认一次信任。若 MCP 尚未配置，直接运行 supervision agent-hooks install --scope global --agent qoder。其他 AI 平台由我在看板「设置 → 自动监理」中勾选平台后安装。</textarea>
      <div class="row" style="margin-top:6px">
        <button id="auto-copy" class="primary">复制安装提示词</button>
        <span id="auto-prompt-msg"></span>
      </div>
    </div>
  </section>

  <section id="sec-daemon">
    <h2>后台常驻与开机自启</h2>
    <div class="hint info">开启后：登录电脑时自动在后台运行监理（<code>http://127.0.0.1:9211</code> 看板与文件监听自动检查，不弹出浏览器），异常退出后自动重启，无需保持终端窗口；仅监听本机 127.0.0.1。关闭后不再随开机启动。</div>
    <div id="daemon-line" class="meta" style="margin-top:0">正在检查</div>
    <div class="row" style="margin-top:8px">
      <button class="primary" id="daemon-toggle">开启开机自启（后台常驻）</button>
      <span id="daemon-msg"></span>
    </div>
    <div class="meta" id="daemon-note" style="margin:0"></div>
  </section>

  <section id="sec-env">
    <h2>运行环境（检查程序所需工具）</h2>
    <div class="meta" style="margin-top:0">内置检查（命名、大小、禁用词、图片尺寸等）无需额外工具；仅「运行命令 / 运行脚本」类规则（含方法论的检查程序）需要对应运行环境（node / ruby / python3 / go 等）。看板启动时如缺失会给出提示，本页可一键安装。</div>
    <div id="env-line" class="meta" style="margin-top:6px">正在检查</div>
    <div id="env-list" style="margin-top:6px"></div>
    <div class="row" style="margin-top:6px">
      <button id="env-recheck">重新检查</button>
      <button class="primary" id="env-install-all" hidden>一键安装缺失工具</button>
      <span id="env-msg"></span>
    </div>
  </section>

  <section id="sec-llm">
    <h2>AI 模型（可选）</h2>
    <div class="hint info">不启用时全部功能照常使用。启用后，标记「AI 审阅」的规则会请求 AI 给出参考意见，级别为「仅参考」或「人工确认」，<b>永不拦截交付</b>。</div>
    <div class="row">
      <label class="inline"><input type="checkbox" id="llm-enabled"> 启用 AI 模型</label>
      <label>协议类型<select id="llm-protocol"><option value="openai">OpenAI 兼容</option><option value="anthropic">Anthropic</option></select></label>
      <label>模型名<input type="text" id="llm-model" placeholder="例如 gpt-4o-mini / claude-sonnet-4-5" style="width:240px"></label>
      <label>服务地址<input type="text" id="llm-base" placeholder="https://api.openai.com/v1" style="width:300px"></label>
    </div>
    <div class="row">
      <label>API Key<input type="password" id="llm-key" placeholder="sk-…" style="width:300px" autocomplete="off"></label>
      <label>单次检查最多调用 AI 次数<input type="number" id="llm-maxcalls" min="1" max="100" value="4" style="width:130px"></label>
      <button class="primary" id="llm-save">保存模型设置</button>
      <span id="llm-msg"></span>
    </div>
  </section>

  <section id="sec-gate">
    <h2>发布前验收规则</h2>
    <div class="meta" style="margin-top:0">对所有项目生效（对应配置项 <code>require_review</code>）。策略中另有同含义开关，仅对绑定该策略的检查生效。</div>
    <div class="row">
      <label class="inline"><input type="checkbox" id="gate-req"> 发布前验收时，「人工确认」项必须由本人确认后方可放行</label>
    </div>
    <div class="row">
      <button class="primary" id="gate-save">保存验收规则</button>
      <span id="gate-msg"></span>
    </div>
  </section>

  <section id="sec-paths">
    <h2>数据位置</h2>
    <div class="meta" id="paths-line" style="margin:0">—</div>
    <div class="meta" style="margin-bottom:0"><a href="/insights">查看跨项目统计</a></div>
  </section>
</main>
<script>
"""
    + COMMON_JS
    + """
let mcpConfigText = "";
async function loadMcpConfig() {
  const client = document.getElementById("mcp-client").value;
  const data = await api("GET", "/api/v1/mcp-config?client=" + encodeURIComponent(client));
  mcpConfigText = data.text || "";
  document.getElementById("mcp-text").textContent = mcpConfigText || "（获取失败，可运行 supervision mcp-config 查看）";
}
document.getElementById("mcp-client").onchange = () => loadMcpConfig();
document.getElementById("mcp-copy").onclick = async () => {
  const m = document.getElementById("mcp-msg");
  try { await navigator.clipboard.writeText(mcpConfigText); m.className = "hint ok"; m.textContent = "已复制，粘贴到 AI 客户端配置后请重启该客户端"; }
  catch (e) { m.className = "hint warn"; m.textContent = "复制失败，请手动选中上方配置复制"; }
};
document.getElementById("ai-copy").onclick = async () => {
  const ta = document.getElementById("ai-prompt");
  const m = document.getElementById("ai-msg");
  try { await navigator.clipboard.writeText(ta.value); m.className = "hint ok"; m.textContent = "已复制，请粘贴给 AI 助手"; }
  catch (e) { ta.select(); try { document.execCommand("copy"); m.className = "hint ok"; m.textContent = "已复制"; } catch (e2) { m.className = "hint warn"; m.textContent = "请手动全选复制"; } }
};

async function loadSettings() {
  const s = await api("GET", "/api/v1/settings");
  if (!s.ok) return;
  const llm = s.llm || {};
  document.getElementById("llm-enabled").checked = !!llm.enabled;
  document.getElementById("llm-protocol").value = llm.protocol === "anthropic" ? "anthropic" : "openai";
  document.getElementById("llm-model").value = llm.model || "";
  document.getElementById("llm-base").value = llm.base_url || "";
  document.getElementById("llm-key").value = llm.api_key || "";
  document.getElementById("llm-maxcalls").value = llm.max_calls || 4;
  const rr = (s.gate || {}).require_review;
  document.getElementById("gate-req").checked = rr === true || (Array.isArray(rr) && rr.length > 0);
  const m = s.mcp || {};
  const line = document.getElementById("mcp-status-line");
  if (m.connected) { line.innerHTML = '<span class="pill green">已接通</span> AI 客户端近期有活动（' + esc(m.last_seen || "") + " · " + esc(m.last_method || "") + "）"; }
  else if (m.last_seen) { line.innerHTML = '<span class="pill gray">已配置，近期无调用</span> 上次活动：' + esc(m.last_seen) + "（" + esc(m.last_method || "") + "）。AI 仅在对话框中调用平台工具；超过 5 分钟无调用即显示本状态，下次调用自动接通，无需处理"; }
  else { line.innerHTML = '<span class="pill gray">未配置</span> 按下方两步配置即可'; }
  document.getElementById("paths-line").innerHTML = "平台数据：<code>" + esc(s.home || "") + "</code>；设置文件：<code>" + esc(s.config_path || "") + "</code>。数据仅保存在本机。";
}
document.getElementById("llm-save").onclick = async () => {
  const msg = document.getElementById("llm-msg");
  const body = { llm: {
    enabled: document.getElementById("llm-enabled").checked,
    protocol: document.getElementById("llm-protocol").value,
    model: document.getElementById("llm-model").value.trim(),
    base_url: document.getElementById("llm-base").value.trim(),
    api_key: document.getElementById("llm-key").value,
  } };
  const mc = document.getElementById("llm-maxcalls").value.trim();
  if (mc) body.llm.max_calls = Number(mc);
  const data = await api("POST", "/api/v1/settings", body);
  msg.className = "hint " + (data.ok ? "ok" : "bad");
  msg.textContent = data.ok ? "已保存模型设置" : ("保存失败：" + (data.error || JSON.stringify(data.errors || data)));
};
document.getElementById("gate-save").onclick = async () => {
  const msg = document.getElementById("gate-msg");
  const on = document.getElementById("gate-req").checked;
  const data = await api("POST", "/api/v1/settings", { gate: { require_review: on } });
  msg.className = "hint " + (data.ok ? "ok" : "bad");
  msg.textContent = data.ok ? (on ? "已保存：发布前验收将要求本人签核「人工确认」项" : "已保存：不再要求本人签核") : ("保存失败：" + (data.error || ""));
};

async function loadAutoSettings() {
  const line = document.getElementById("auto-status-line");
  const targetsEl = document.getElementById("auto-targets");
  const a = await api("GET", "/api/v1/auto");
  if (!a || a.ok === false) { line.textContent = "自动监理状态获取失败"; return; }
  const w = a.watch || {};
  const hk = a.hooks || {};
  const labels = hk.labels || {};
  const parts = [];
  if (w.alive) {
    parts.push('<span class="pill green">文件监听运行中</span> 每 ' + esc(String(w.interval ?? "?")) + " 秒扫描一次文件，文件修改后约 " + Math.max(2, Math.ceil(Number(w.debounce || 0) + 2)) + " 秒内自动重新检查");
  } else {
    parts.push('<span class="pill yellow">文件监听未运行</span> 运行 <code>supervision start</code> 启动看板，或在下方「后台常驻与开机自启」一键开启');
  }
  const g = hk.global || {};
  const gl = Object.keys(g).filter(k => (g[k] || {}).installed).map(k => labels[k] || k);
  parts.push(gl.length ? '<span class="pill green">Agent 钩子（全局）：' + esc(gl.join("、")) + "</span>" : '<span class="pill gray">Agent 钩子（全局）：未安装</span>');
  const detected = hk.detected || [];
  parts.push("本机识别的 Agent：" + (detected.length ? esc(detected.map(x => labels[x] || x).join("、")) : "未检测到，默认按 Qoder CN 安装"));
  line.innerHTML = parts.join("　");
  const targets = (hk.targets || []).filter(t => t.scope === "project");
  let targetTxt = "";
  if (targets.length) {
    const byProj = {};
    targets.forEach(t => {
      const e = byProj[t.project] = byProj[t.project] || { on: [], off: [] };
      (t.installed ? e.on : e.off).push(labels[t.agent] || t.agent);
    });
    targetTxt = "各项目钩子：" + Object.entries(byProj).map(([pid, v]) =>
      `<code>${esc(pid)}</code>：` + (v.on.length ? "已安装 " + esc(v.on.join("、")) + (v.off.length ? `；未安装 ${esc(v.off.join("、"))}` : "") : "未安装")
    ).join("　");
  } else {
    targetTxt = "暂无已登记项目。钩子写入项目本地配置（.qoder / .claude / .codebuddy / .trae / .codex），不修改项目其他文件。";
  }
  targetsEl.innerHTML = targetTxt;
}
async function autoHookAction(action) {
  const msg = document.getElementById("auto-msg");
  const picked = await hookAgentPicker({ action, project: null });
  if (!picked) return;
  if (!picked.agents.length) { msg.className = "hint info"; msg.textContent = action === "uninstall" ? "当前没有已安装的钩子。" : "未检测到可安装的平台。"; return; }
  const r = await api("POST", "/api/v1/agent-hooks", { action, scope: "project", agents: picked.agents });
  if (!r || !r.ok) { msg.className = "hint bad"; msg.textContent = ((r && r.error) || "操作失败"); return; }
  const n = (r.targets || []).filter(t => action === "install" ? t.installed : !t.installed).length;
  msg.className = "hint ok";
  msg.textContent = action === "install"
    ? `已为所选平台安装 ${n} 个配置。AI 下次会话开始时生效：每次修改文件后自动检查，拦截问题回传给 AI 修复，未修复完成不会结束。`
    : `已删除 ${n} 个钩子配置，项目其他设置保留。`;
  await loadAutoSettings();
}
function renderEnv(d) {
  const line = document.getElementById("env-line");
  const list = document.getElementById("env-list");
  const reqs = d.requirements || [];
  const missing = d.missing || [];
  if (!reqs.length) {
    line.innerHTML = '<span class="pill green">齐全</span> 当前无需额外运行环境的规则；内置检查无依赖';
    list.innerHTML = "";
    document.getElementById("env-install-all").hidden = true;
    return;
  }
  line.innerHTML = missing.length
    ? `<span class="pill yellow">缺少 ${missing.length} 项</span> 依赖这些工具的检查程序无法执行：点击下方「一键安装缺失工具」，或复制命令手动安装，完成后点击「重新检查」`
    : '<span class="pill green">齐全</span> 规则所需的全部运行环境均已安装';
  list.innerHTML = reqs.map(r => {
    const who = (r.needed_by || []).map(n => `${n.kind}《${n.id}》`).join("、");
    const detail = (r.needed_by || []).map(n => n.detail).join(" · ");
    let act;
    if (r.found) act = `<span class="pill green">✓ 已安装</span>`;
    else if ((r.install || {}).can_auto) act = `<button class="env-install primary" data-tool="${esc(r.tool)}">一键安装 ${esc(r.tool)}</button><div class="meta" style="margin:2px 0 0">${esc((r.install || {}).command || "")}</div>`;
    else act = `<span class="pill red">缺失</span> 手动安装：<code>${esc((r.install || {}).command || "")}</code><div class="meta" style="margin:2px 0 0">${esc((r.install || {}).hint || "")}</div>`;
    return `<div class="lib-row" style="padding:8px 12px"><div class="lib-main"><b>${esc(r.tool)}</b> <span class="pk-meta">${r.found ? esc(r.path || "") : "未找到"}</span><div class="meta" style="margin:2px 0 0">依赖该工具的检查：${esc(who)}${detail ? " · " + esc(detail) : ""}</div></div><div class="lib-actions">${act}</div></div>`;
  }).join("");
  document.getElementById("env-install-all").hidden = !missing.some(m => (m.install || {}).can_auto);
  document.querySelectorAll("#env-list .env-install").forEach(b => b.onclick = () => installEnv(b.dataset.tool));
}
async function installEnv(tool) {
  const msg = document.getElementById("env-msg");
  msg.className = "hint info";
  msg.textContent = `正在安装 ${tool}，通常需要 1-2 分钟。`;
  const r = await api("POST", "/api/v1/env/install", tool ? { tool } : {});
  const results = (r && r.results) || [];
  const bad = results.filter(x => !x.ok);
  if (!results.length) { msg.className = "hint ok"; msg.textContent = "运行环境已齐全，无需安装"; }
  else if (!bad.length) { msg.className = "hint ok"; msg.textContent = "已安装：" + results.map(x => x.tool).join("、") + "。如仍显示缺失：重启看板，或将安装目录加入 PATH"; }
  else { msg.className = "hint bad"; msg.textContent = "自动安装失败：" + bad.map(x => `${x.tool}（${x.error || ""}，可手动执行 ${x.command}`).join("；") + "）"; }
  const d = await api("GET", "/api/v1/env");
  if (d && d.ok) renderEnv(d);
}
async function loadEnvSettings() {
  const d = await api("GET", "/api/v1/env");
  if (d && d.ok) renderEnv(d);
}
document.getElementById("env-recheck").onclick = () => { document.getElementById("env-msg").textContent = ""; loadEnvSettings(); };
document.getElementById("env-install-all").onclick = () => installEnv("");
document.getElementById("auto-install-all").onclick = () => autoHookAction("install");
document.getElementById("auto-uninstall-all").onclick = () => autoHookAction("uninstall");
document.getElementById("auto-copy").onclick = async () => {
  const ta = document.getElementById("auto-prompt");
  const m = document.getElementById("auto-prompt-msg");
  try { await navigator.clipboard.writeText(ta.value); m.className = "hint ok"; m.textContent = "已复制，请粘贴给 AI 助手"; }
  catch (e) { ta.select(); try { document.execCommand("copy"); m.className = "hint ok"; m.textContent = "已复制"; } catch (e2) { m.className = "hint warn"; m.textContent = "复制失败，请手动全选复制"; } }
};

let DAEMON_STATE = null;
async function loadDaemonSettings() {
  const line = document.getElementById("daemon-line");
  const btn = document.getElementById("daemon-toggle");
  const note = document.getElementById("daemon-note");
  const d = await api("GET", "/api/v1/daemon");
  DAEMON_STATE = d;
  if (!d || !d.supported) {
    line.innerHTML = '<span class="pill gray">当前系统不支持</span> ' + esc((d && d.error) || "仅 macOS / Linux 支持开机自启与后台常驻");
    btn.hidden = true; note.textContent = "";
    return;
  }
  btn.hidden = false;
  if (d.installed) {
    line.innerHTML = d.healthy
      ? '<span class="pill green">已开启</span> 开机自动启动，后台运行中（' + esc(d.url || "") + '）'
      : '<span class="pill yellow">已开启</span> 开机自动启动，当前未响应；可能正在启动或刚被关闭';
    btn.textContent = "关闭开机自启 / 后台常驻";
    btn.className = "";
    note.textContent = "可随时在本页关闭。关闭将停止后台服务，但不会删除项目、规则包、报告或日志。";
  } else {
    line.innerHTML = '<span class="pill gray">未开启</span> 当前仅为手动打开的看板；开启后，登录电脑时自动在后台运行监理。';
    btn.textContent = "开启开机自启（后台常驻）";
    btn.className = "primary";
    note.textContent = "开启前会请求确认授权：为当前用户写入开机启动项，无需管理员权限。";
  }
}
document.getElementById("daemon-toggle").onclick = async () => {
  const msg = document.getElementById("daemon-msg");
  const d = DAEMON_STATE || {};
  if (d.installed) {
    const ok = await uiConfirm({
      title: "关闭开机自启与后台常驻",
      lines: [
        "将停止后台服务并删除其开机启动项：看板 http://127.0.0.1:9211 将不可用，之后开机不再自动启动。",
        "不会删除任何项目、规则包、报告或日志；需要时可用 ./start.sh 或 supervision start 重新打开。",
      ],
      okText: "关闭并停止",
      danger: true,
    });
    if (!ok) return;
    msg.className = "hint info"; msg.textContent = "正在关闭后台服务";
    await api("POST", "/api/v1/daemon", { action: "uninstall" }).catch(() => null);
    await new Promise(r => setTimeout(r, 800));
    const chk = await api("GET", "/api/v1/daemon").catch(() => null);
    if (chk && chk.supported) {
      msg.className = "hint ok"; msg.textContent = "已关闭开机自启并停止后台服务。";
      DAEMON_STATE = chk; await loadDaemonSettings();
    } else {
      msg.className = "hint ok"; msg.textContent = "已关闭开机自启，后台服务已停止（页面刷新将不可用；需要时用 ./start.sh 重新打开）。";
    }
    return;
  }
  const ok = await uiConfirm({
    title: "开启开机自启与后台常驻",
    lines: [
      "将为当前用户目录写入开机启动项（macOS LaunchAgent / Linux systemd --user，无需管理员权限）：登录电脑后自动在后台运行监理。",
      "后台常驻即 localhost:9211 看板与文件监听自动检查，不弹出浏览器；仅监听本机 127.0.0.1，不对外网开放。",
      "可随时返回本页关闭，或运行 supervision daemon uninstall。",
    ],
    okText: "授权并开启",
  });
  if (!ok) return;
  msg.className = "hint info"; msg.textContent = "正在开启";
  const r = await api("POST", "/api/v1/daemon", { action: "install", consent: true }).catch(() => null);
  if (r && r.ok) { msg.className = "hint ok"; msg.textContent = "已开启：开机自动启动、后台常驻运行中。"; }
  else { msg.className = "hint bad"; msg.textContent = "开启失败：" + ((r && (r.error || r.load_error)) || "请稍后再试"); }
  await loadDaemonSettings();
};
initHeader();
loadSettings();
loadMcpConfig();
loadAutoSettings();
loadDaemonSettings();
loadEnvSettings();
</script>
</body>
</html>
"""
)


INSIGHTS_HTML = (
    """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%233b5bdb'/%3E%3Cpath d='M7 12.5l3 3 7-7' fill='none' stroke='%23fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<title>Project Supervision — 洞察</title>
<style>"""
    + STYLE
    + """</style>
</head>
<body>
"""
    + _header("insights")
    + """
<main>
  <div class="page-head"><div><a class="meta" href="/settings">← 返回设置</a><h1 class="page-title">洞察</h1><p class="page-sub">跨项目统计：所有项目的检查历史、高频问题、到期提醒与 AI 用量。</p></div></div>
  <div id="ins" class="empty">正在加载</div>
</main>
<script>
"""
    + COMMON_JS
    + """
const statusChip = (st) => `<span class="pill ${esc(st === "red" ? "red" : st === "yellow" ? "yellow" : st === "green" ? "green" : "gray")}">${esc(statusLabel(st))}</span>`;
function historyStrip(history) {
  if (!history || !history.length) return `<span class="meta">（无历史报告）</span>`;
  return history.slice(-40).map(h => {
    const c = h.status === "red" ? "#b3261e" : (h.status === "yellow" ? "#d99a1e" : (h.status === "green" ? "#2f9e5f" : "#c9ced6"));
    return `<span style="display:inline-block;width:10px;height:16px;margin-right:3px;border-radius:2px;vertical-align:middle;background:${c}" title="${esc(h.generated_at || h.name)} · ${esc(statusLabel(h.status))} · 拦截 ${h.block} · 提醒 ${h.warn}"></span>`;
  }).join("");
}
async function loadInsights() {
  const data = await api("GET", "/api/v1/insights");
  const el = document.getElementById("ins");
  const projects = data.projects || [];
  if (!projects.length) { el.className = "empty"; el.textContent = "暂无已登记项目：请到看板登记项目"; return; }
  el.className = "";
  let html = `<section><h2>项目总览（历史条：红表示拦截；黄表示提醒或人工确认；绿表示通过）</h2>`;
  html += projects.map(p => `
    <div class="card">
      <div class="card-head" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><span class="lib-name">${esc(p.name)}</span><span class="pk-meta">${esc(p.id)}</span>${statusChip(p.status)}
        ${p.llm_usage && p.llm_usage.calls ? `<span class="meta">AI 调用 ${p.llm_usage.calls} 次 · 输入 ${p.llm_usage.prompt_tokens} tokens · 输出 ${p.llm_usage.completion_tokens} tokens</span>` : ""}
      </div>
      <div class="meta">${esc(p.path || "")}</div>
      <div style="margin:6px 0">${historyStrip(p.history)}</div>
      ${(p.top_rules || []).length ? `<div class="meta">高频问题：${p.top_rules.map(r => `<code>${esc(r.rule_id)}</code> × ${r.count}`).join(" · ")}</div>` : ""}
      <div class="meta">豁免记录 ${p.waivers.length} 条 · 人工确认记录 ${p.signoffs.length} 条 · 历史报告 ${p.history.length} 份</div>
    </div>`).join("");
  html += `</section>`;

  html += `<section><h2>到期提醒（≤14 天或已过期）</h2>`;
  const ws = data.expiring_waivers || [], ss = data.expiring_signoffs || [];
  html += ws.length
    ? `<table class="simple"><thead><tr><th>项目</th><th>规则</th><th>文件范围</th><th>到期</th><th>状态</th><th>原因</th></tr></thead><tbody>` +
      ws.map(r => `<tr><td>${esc(r.project)}</td><td><code>${esc(r.rule)}</code></td><td><code>${esc(r.glob)}</code></td><td>${esc(r.expires || "长期")}</td><td>${r.status === "expired" ? `已过期 ${r.days} 天` : `剩余 ${r.days} 天`}</td><td>${esc(r.reason || "")}</td></tr>`).join("") +
      `</tbody></table>`
    : `<div class="meta">无即将到期的豁免记录</div>`;
  html += ss.length
    ? `<table class="simple"><thead><tr><th>项目</th><th>规则</th><th>文件范围</th><th>到期</th><th>状态</th><th>负责人</th></tr></thead><tbody>` +
      ss.map(r => `<tr><td>${esc(r.project)}</td><td><code>${esc(r.rule)}</code></td><td><code>${esc(r.glob)}</code></td><td>${esc(r.expires || "长期")}</td><td>${r.status === "expired" ? `已过期 ${r.days} 天` : `剩余 ${r.days} 天`}</td><td>${esc(r.owner || "-")}</td></tr>`).join("") +
      `</tbody></table>`
    : `<div class="meta">无即将到期的人工确认记录</div>`;
  html += `</section>`;

  html += `<section><h2>全局高频规则（Top 10）</h2>`;
  html += (data.top_rules || []).length
    ? `<table class="simple"><thead><tr><th>规则</th><th>命中次数（各项目近 60 份报告汇总）</th></tr></thead><tbody>` +
      data.top_rules.map(r => `<tr><td><code>${esc(r.rule_id)}</code></td><td>${r.count}</td></tr>`).join("") +
      `</tbody></table>`
    : `<div class="meta">暂无命中记录</div>`;
  html += `<div class="meta">AI 用量合计：调用 ${data.llm_usage.calls} · 输入 ${data.llm_usage.prompt_tokens} tokens · 输出 ${data.llm_usage.completion_tokens} tokens · 生成于 ${esc(data.generated_at)}</div></section>`;
  el.innerHTML = html;
  decorateSections();
}
initHeader();
loadInsights();
</script>
</body>
</html>
"""
)

# 兼容旧引用：看板 / 监理库的别名
DASHBOARD_HTML = INDEX_HTML
RULEPACKS_HTML = LIBRARY_HTML
METHODOLOGIES_HTML = LIBRARY_HTML
STRATEGIES_HTML = LIBRARY_HTML
