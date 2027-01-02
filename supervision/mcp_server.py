"""MCP server over stdio (newline-delimited JSON-RPC 2.0).

31 tools — every platform capability is reachable from pure conversation:
status/check/report · add/remove project · rulepack list/import/create/export/remove · compose_rulepack ·
methodology list/import/apply/remove · attach · gate ·
waive/signoff · config · insights · doctor · demo · set_paused · journal · agent_hooks · allow_command.
（「策略」已并入规则包：合并规则包、调整规则级别、要求本人签核均使用 supervision_compose_rulepack。）
Run with `supervision mcp` (stdin/stdout); diagnostics go to stderr only.
"""

import json
import os
import sys
from pathlib import Path

from . import __version__, approvals, rulepack as rp
from .config import ConfigError, find_project_entry, get_home, load_registry, write_json_atomic
from .rulepack import PackError
from .state import now_iso
from .server import latest_report, project_rows
from .service import aggregate_exit, perform_check, perform_checks

TOOL_DEFS = [
    {
        "name": "supervision_status",
        "description": "查询监理状态：返回已登记项目的最近状态、summary 与 findings 摘要；传 project 只查询单个项目。文件有变更时先自动补检再返回最新结果，任意时刻调用均返回当前状态。",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "项目 id 或路径（可选）"}},
        },
    },
    {
        "name": "supervision_check",
        "description": "对项目立即执行一次检查，返回 status / summary / findings。硬规则：每次写入或修改项目文件后必须立即调用本工具；存在未豁免的 block 时必须按 findings[].fix 修复至无拦截，再继续或结束回复。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "rulepacks": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选：临时覆盖 default 通道绑定的规则包 id 列表",
                },
                "lane": {"type": "string", "description": "可选：只检查指定监理通道（default 或方法论模板 / 策略通道 id）"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "supervision_report",
        "description": "读取项目最近一次完整 report.json（report/v0 协议）。",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "项目 id 或路径"}},
            "required": ["project"],
        },
    },
    {
        "name": "supervision_rulepack_list",
        "description": "列出已安装的规则包：id / version / verified / 规则数 / scope 层级 / scope_label / project 归属项目 / 哈希。scope 取值为 generic（通用级）或 project（项目级）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "supervision_methodology_list",
        "description": "列出已导入的方法论模板：门禁 / 红线 / 检查程序 / 关联规则包 / scope 层级 / scope_label / project 归属项目。scope 取值为 generic（通用级）或 project（项目级）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "supervision_methodology_apply",
        "description": "将已导入的方法论模板接入项目：复制检查程序脚本、绑定规则包、写入命令白名单、写入审计清单；不覆盖已有文件",
        "inputSchema": {
            "type": "object",
            "properties": {
                "methodology": {"type": "string", "description": "已导入的方法论 id，如 game-engineering-methodology / export-kit"},
                "project": {"type": "string", "description": "项目 id 或目录路径"},
            },
            "required": ["methodology", "project"],
        },
    },
    {
        "name": "supervision_add_project",
        "description": "登记一个本地项目目录：可自动探测并写入 .supervision/project.json、绑定规则包并立即执行首次检查；默认并为本项目安装调用方 Agent 自己所在平台的自动监理钩子（hooks:false 可关闭）。纯对话配置平台的第一步",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "项目目录绝对路径"},
                "name": {"type": "string", "description": "显示名（可选）"},
                "id": {"type": "string", "description": "项目 id（可选，默认取目录名）"},
                "rulepacks": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "绑定到 default 通道的规则包 id 列表（可选）",
                },
                "detect": {"type": "boolean", "description": "配置缺失时自动探测并生成 .supervision/project.json（默认 true）"},
                "check": {"type": "boolean", "description": "登记后立即执行首次检查（默认 true）"},
                "hooks": {"type": "boolean", "description": "登记后为本项目安装自动监理钩子（默认 true：只装调用方 Agent 自己所在平台）"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "supervision_import_rulepack",
        "description": "导入规则包（本机目录或 zip 路径）：执行 schema 校验、fixtures 试跑后安装。层级需调用方判断并在 scope/project 中声明；未声明时沿用规则包清单自身的 scope，缺省为通用级。向用户说明该包为通用级还是项目级，取返回的 pack.scope_label。更新已有规则包：先调用 supervision_rulepack_list 确认现有 id 与 version，保持同一 id 不变并升 version 后重新导入；同一 id 会替换旧安装副本，已绑定项目无需重新绑定，下次 check 自动使用新版；不要先执行 remove。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "规则包目录或 zip 的绝对路径"},
                "trust_script": {"type": "boolean", "description": "信任规则包内 script 规则（默认 false）"},
                "scope": {
                    "type": "string",
                    "enum": ["generic", "project"],
                    "description": "层级：generic 通用级，任何项目可绑；project 项目级，只属于 project 指定的项目，其它项目不能绑定、不能引用其规则。检查对象位于某个项目内时选 project；跨项目可复用的通用规则选 generic",
                },
                "project": {"type": "string", "description": "scope=project 时的归属项目 id，如 my-app；只给 project 不给 scope 时按项目级处理"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "supervision_import_methodology",
        "description": "导入外部方法论（Skill 目录 / methodology.json / Markdown / zip 路径）为模板，生成模板规则包与审计清单。层级需调用方判断并在 scope/project 中声明；未声明时沿用方法论清单自身的 scope，缺省为通用级；其生成的规则包跟随同一层级。向用户说明该模板为通用级还是项目级，取返回的 methodology.scope_label。更新已有方法论：先调用 supervision_methodology_list 确认现有 id 与 version，保持同一 id 不变并升 version 后重新导入，替换模板并重新生成 <id>.gates；已绑定项目无需重新绑定，不要先执行 remove。已 apply 进项目的检查程序脚本不会被覆盖：新增脚本需再次 apply；修改已有脚本内容需显式更新项目内的脚本。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "方法论目录 / zip / md 的绝对路径"},
                "with_llm_review": {"type": "boolean", "description": "附加 LLM 审阅规则（advisory，默认 false）"},
                "trust_script": {"type": "boolean", "description": "信任自带规则包内 script 规则（默认 false）"},
                "scope": {
                    "type": "string",
                    "enum": ["generic", "project"],
                    "description": "层级：generic 通用级，任何项目可绑；project 项目级，只属于 project 指定的项目，其它项目不能绑定",
                },
                "project": {"type": "string", "description": "scope=project 时的归属项目 id，如 my-app"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "supervision_attach",
        "description": "为项目绑定或解绑规则包，或接入或取消方法论模板（配置即加载：模板成为独立监理通道并接入检查程序）。规则包是唯一绑定单位，原「策略」已并入规则包；需要合并规则包或调严时，先用 supervision_compose_rulepack 生成组合规则包再绑定。项目级规则包与方法论只属于原项目，绑定到其它项目会被拒绝。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "rulepacks": {"type": "array", "items": {"type": "string"}, "description": "要绑定的规则包 id 列表"},
                "methodologies": {"type": "array", "items": {"type": "string"}, "description": "要绑定的方法论模板 id 列表，等同绑定其规则包并接入检查程序"},
                "remove_rulepacks": {"type": "array", "items": {"type": "string"}},
                "remove_methodologies": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["project"],
        },
    },
    {
        "name": "supervision_gate",
        "description": "出口门禁校验，只校验不写戳：返回 ok / reasons / lanes；是否可出包、可发布以本结果为准。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "stage": {"type": "string", "enum": ["pack", "release", "export"], "description": "出口阶段（默认 pack）"},
                "lane": {"type": "string", "description": "可选：只看指定监理通道"},
                "require_review": {"type": "boolean", "description": "可选：本次强制要求 review 已签核"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "supervision_waive",
        "description": "登记一条豁免：需 rule + glob + reason，expires 与 owner 可选。expires 不填即长期有效，直到用户手动恢复检查。需在用户明确同意后才调用；不得用于掩盖 block",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "rule": {"type": "string"},
                "glob": {"type": "string"},
                "reason": {"type": "string"},
                "expires": {"type": "string", "description": "到期日 YYYY-MM-DD（可空，表示长期有效至手动恢复）"},
                "owner": {"type": "string"},
            },
            "required": ["project", "rule", "glob", "reason"],
        },
    },
    {
        "name": "supervision_baseline",
        "description": "存量基线（只减不增）：把当前已存在的问题记为基线内旧问题，不阻断、不计入当前问题；此后新增的问题照常拦截。action=show 查看；action=update 用最近一次检查结果更新基线，只允许收紧缩小，扩大基线或初次建立需 force=true 并先向用户说明；action=clear 清空。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "action": {"type": "string", "enum": ["show", "update", "clear"], "description": "默认 show"},
                "force": {"type": "boolean", "description": "action=update 时接受比现有基线更多或更大的问题，需先向用户说明理由"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "supervision_relocate_project",
        "description": "项目目录移动或改名后重新定位登记：把登记的 path 改为新目录，只修改登记信息，不改动任何项目文件。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或旧路径"},
                "path": {"type": "string", "description": "新目录路径"},
            },
            "required": ["project", "path"],
        },
    },
    {
        "name": "supervision_signoff",
        "description": "人工签核一个 review 项：需在用户或负责人确认后调用，AI 不得代签",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "rule": {"type": "string"},
                "glob": {"type": "string", "description": "默认 **/*"},
                "reason": {"type": "string"},
                "owner": {"type": "string"},
                "expires": {"type": "string", "description": "到期日 YYYY-MM-DD（可空，表示长期有效）"},
            },
            "required": ["project", "rule", "reason"],
        },
    },
    {
        "name": "supervision_remove_project",
        "description": "删除项目登记：只删除平台登记信息与状态数据，不改动项目文件",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "项目 id 或路径"}},
            "required": ["project"],
        },
    },
    {
        "name": "supervision_doctor",
        "description": "环境与项目诊断：逐项给出通过、提醒、不通过结论及对应修复命令，含检查程序所需运行环境（node / ruby / python3 等）。传 project 只诊断单个项目；传 fix:true 尝试安装缺失的运行环境，使用系统包管理器（如 macOS Homebrew），需在用户同意后调用",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径（可选）"},
                "fix": {"type": "boolean", "description": "可选：缺少运行环境时尝试自动安装，需在用户同意后调用"},
            },
        },
    },
    {
        "name": "supervision_insights",
        "description": "跨项目治理洞察：各项目历史状态条 / 高频规则 / 到期豁免与签核台账 / LLM 用量。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "supervision_demo",
        "description": "生成示例工作区 ~/.supervision/demo：2 个示例项目、4 个示例规则包、1 个组合规则包、4 个方法论模板、示例豁免与首次检查；可重复执行以重置示例区，不影响外部项目",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "supervision_config",
        "description": "读取或写入全局配置 ~/.supervision/config.toml，含 [llm] / [server] / [gate] / [storage]。不传 text 表示读取；传 text 表示校验并保存",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "可选的完整 config.toml 文本（写入）"}},
        },
    },
    {
        "name": "supervision_rulepack_create",
        "description": "用 manifest + fixtures 直接创建并安装规则包，等价于网页「高级：手动创建一个规则包」。提供 fixtures 时才会标记为 verified。层级需调用方判断：仅单个项目使用的检查（该项目自身的文档、脚本、命令）传 scope:'project' 与 project:'<项目id>'；跨项目可复用的通用规则传 scope:'generic' 或省略，缺省为通用级。也可把 scope/project 写入 manifest。向用户说明该包为通用级还是项目级，取返回的 pack.scope_label。更新已有规则包：先调用 supervision_rulepack_list 确认现有 id 与 version，保持同一 id 不变并升 version、更新 fixtures 后重新 create，会替换旧安装副本，已绑定项目无需重新绑定；不要先执行 remove。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest": {"type": "object", "description": "Rulepack v0 清单对象，含 schema/id/version/rules 等字段，见 docs/rulepack-spec.md；可含 scope/project"},
                "fixtures": {
                    "type": "object",
                    "description": "{good: {相对路径: 文本}, bad: {相对路径: 文本}}（可选；提供后才会验证为 verified）",
                    "properties": {
                        "good": {"type": "object"},
                        "bad": {"type": "object"},
                    },
                },
                "scope": {
                    "type": "string",
                    "enum": ["generic", "project"],
                    "description": "层级：generic 通用级；project 项目级，只属于 project 指定的项目。传值后覆盖 manifest 内的 scope",
                },
                "project": {"type": "string", "description": "scope=project 时的归属项目 id，如 my-app"},
                "trust_script": {"type": "boolean"},
            },
            "required": ["manifest"],
        },
    },
    {
        "name": "supervision_rulepack_export",
        "description": "把已安装规则包导出为确定性 zip，用于备份或迁移至其它机器。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "out": {"type": "string", "description": "输出 zip 路径（可选，默认 ~/.supervision/exports/<id>.zip）"},
            },
            "required": ["id"],
        },
    },
    {
        "name": "supervision_rulepack_remove",
        "description": "删除已安装的规则包：不修改项目配置，项目仍绑定该包时下次检查会提示未安装。仅更新内容时无需删除，同一 id 升 version 重新导入即替换旧副本。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
    {
        "name": "supervision_compose_rulepack",
        "description": "组合规则包（规则复用）：从已安装规则包中挑选规则，以 ref 引用而不复制定义，生成新规则包。可对单条规则调整级别（severity），并可要求发布前验收时人工确认项必须由本人签核。规则包是唯一绑定到项目上的单位，原「策略」已并入规则包。若引用了项目级规则包的规则，组合包自动继承该项目的归属，只能绑定那个项目。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "规则包显示名"},
                "description": {"type": "string"},
                "rules": {
                    "type": "array",
                    "description": "要打包的规则：[{ref: 已有规则 id, severity?: block|warn|review}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ref": {"type": "string"},
                            "severity": {"type": "string", "enum": ["block", "warn", "review"]},
                        },
                    },
                },
                "require_review": {
                    "description": "true 或阶段数组（如 ['release']）",
                    "anyOf": [{"type": "boolean"}, {"type": "array", "items": {"type": "string"}}],
                },
            },
            "required": ["name", "rules"],
        },
    },
    {
        "name": "supervision_methodology_remove",
        "description": "删除方法论模板：默认同时删除其安装的规则包，keep_rulepacks=true 时保留。仅更新内容时无需删除，同一 id 升 version 重新导入即替换。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "keep_rulepacks": {"type": "boolean", "description": "默认 false，同时删除模板生成的规则包"},
            },
            "required": ["id"],
        },
    },
    {
        "name": "supervision_set_paused",
        "description": "启动或暂停单个项目的监理：暂停后文件监听不再自动检查，手动 check 仍可用；状态变化写入监理日志",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "paused": {"type": "boolean", "description": "true 为暂停，false 为启动"},
            },
            "required": ["project", "paused"],
        },
    },
    {
        "name": "supervision_journal",
        "description": "读取项目的监理日志：登记、启动与暂停、检查、出口校验、豁免、签核、绑定等事件，按时间倒序返回。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "limit": {"type": "integer", "description": "最多返回条数（默认 50）"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "supervision_agent_hooks",
        "description": "自动监理钩子：安装、删除或查看钩子。安装后 AI 每次写入文件都会自动被检查，拦截项未修完时不允许结束回复。支持 Qoder CN（.qoder/settings.local.json · ~/.qoder-cn/settings.json）、Claude Code（.claude/*）、WorkBuddy·CodeBuddy（.codebuddy/settings*.json）、Trae（.trae/hooks.json · ~/.trae-cn/hooks.json）、Codex（.codex/hooks.json · ~/.codex/hooks.json）。install 未指定 agent 时只安装调用方 Agent 自己所在平台（由 MCP 客户端信息识别，识别不到时回退 Qoder CN）；要装其他平台或被检测到的全部平台（all）需显式传入。返回 targets 与 next，next 列出安装后仍需用户一次性确认的条目，如 /hooks 信任、Trae 本地自动运行，需原样转告用户",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "install", "uninstall"], "description": "默认 status"},
                "project": {"type": "string", "description": "项目 id 或路径（可选；不传表示所有已登记项目）"},
                "agent": {"type": "string", "enum": ["all", "qoder", "claude", "workbuddy", "trae", "codex"], "description": "install 未指定时只装调用本工具的 Agent 自己所在平台（如 Qoder CN → qoder）；uninstall 默认 all（删除各平台的钩子配置）。要装其他平台或全部检测到的平台（all）需显式传入，并经用户确认"},
                "scope": {"type": "string", "enum": ["project", "global"], "description": "project 为项目本地配置（默认）；global 为用户级配置，对所有项目生效"},
            },
        },
    },
    {
        "name": "supervision_allow_command",
        "description": "为项目放行一条白名单命令（供 command 类规则与检查程序使用）：把 {bin, args_prefix} 写入项目的 commands.allow。当 check 返回「命令不在 commands.allow 白名单中」时，把待放行的命令告知用户并在征得同意后调用本工具；args_prefix 为空表示允许该 bin 的任意参数",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "bin": {"type": "string", "description": "可执行文件名，如 python3 / pytest / npm / go"},
                "args_prefix": {"type": "array", "items": {"type": "string"}, "description": "参数前缀，如 [\"tools/check_api.py\"] 或 [\"run\", \"lint\"]"},
            },
            "required": ["project", "bin"],
        },
    },
    {
        "name": "supervision_brief",
        "description": "按需调用，不在每轮自动调用：生成一页项目监理简报，含状态、检查内容、当前问题与修复方式、上次验收结果，用于向用户或其他 Agent 汇总项目上下文。默认最多列 12 条问题，full=true 列全部。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "项目 id 或路径"},
                "full": {"type": "boolean", "description": "不截断问题列表（默认截到 12 条）"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "supervision_guidance",
        "description": "按需取用指导型方法论：内容为做法指引，不是检查规则。当用户提出想做某类内容或首次接触某类项目（例如开发一款 RPG）时调用。传 query 按主题检索方法论库，匹配主题、名称、说明与文档标题，返回目录与文档清单；query 留空则列出全部。传 id 读取内容：默认截断 6000 字，可用 file 只读其中一篇，full 读取全文；长文档用 offset 分页，返回 total_chars 与 next_offset，避免一次性把大量文本载入上下文。取回内容后据此为用户提供分步建议；检查与拦截仍由规则包负责。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "想找的主题，如 RPG、世界观、游戏设计"},
                "id": {"type": "string", "description": "方法论 id：读取该条指导内容"},
                "file": {"type": "string", "description": "只读其中一篇文档（相对路径，见返回的 docs 列表）"},
                "full": {"type": "boolean", "description": "不截断（默认最多 6000 字）"},
                "offset": {"type": "integer", "description": "从第几个字开始读（默认 0；翻页时传上次返回的 next_offset）"},
                "max_chars": {"type": "integer", "description": "本次最多返回多少字（默认 6000）"},
            },
        },
    },
]


APPROVAL_TOOL_NAMES = {
    "supervision_add_project",
    "supervision_remove_project",
    "supervision_attach",
    "supervision_import_rulepack",
    "supervision_import_methodology",
    "supervision_rulepack_create",
    "supervision_rulepack_remove",
    "supervision_compose_rulepack",
    "supervision_methodology_apply",
    "supervision_methodology_remove",
    "supervision_agent_hooks",
    "supervision_allow_command",
    "supervision_waive",
    "supervision_signoff",
    "supervision_baseline",
    "supervision_relocate_project",
    "supervision_set_paused",
    "supervision_doctor",
    "supervision_demo",
    "supervision_config",
}

_APPROVAL_SUFFIX = (
    "写操作需审批：平台先挂起该调用并返回 needs_approval 与 approval_id；"
    "用户在看板首页点击「允许」（或运行 supervision approvals allow <id>）后，"
    "平台按本次参数直接执行并记录结果，无需再次调用本工具；"
    "如仍带上同一 approval_id 以相同参数重试，仅返回已记录的执行结果，不重复执行。"
)


def approval_summary(name, args):
    """Human summary for write tool calls that need panel approval; None = read-only / not gated."""
    args = args if isinstance(args, dict) else {}
    if name == "supervision_add_project":
        bits = [str(args.get("path") or "")]
        if args.get("id"):
            bits.append(f"id={args.get('id')}")
        if args.get("name"):
            bits.append(f"显示名={args.get('name')}")
        if args.get("rulepacks"):
            bits.append("绑定规则包=" + ", ".join(str(x) for x in (args.get("rulepacks") or [])))
        summary = "登记项目：" + "；".join(b for b in bits if b)
        if args.get("hooks", True) is not False:
            summary += f"；并安装自动检查钩子（{current_client_agent() or 'qoder'}）"
        return summary
    if name == "supervision_remove_project":
        return f"删除项目登记：{args.get('project')}"
    if name == "supervision_attach":
        parts = []
        for key, label in (
            ("rulepacks", "绑定规则包"),
            ("methodologies", "绑定方法论"),
            ("remove_rulepacks", "解绑规则包"),
            ("remove_methodologies", "解绑方法论"),
        ):
            vals = args.get(key) or []
            if vals:
                parts.append(f"{label}=" + ", ".join(str(x) for x in vals))
        return f"修改项目 {args.get('project')} 的绑定：" + ("；".join(parts) if parts else "无变更")
    if name == "supervision_import_rulepack":
        return f"导入规则包：{args.get('path')}（scope={args.get('scope') or '沿用清单声明'}，project={args.get('project') or '无'}）"
    if name == "supervision_import_methodology":
        return f"导入方法论：{args.get('path')}（scope={args.get('scope') or '沿用清单声明'}，project={args.get('project') or '无'}）"
    if name == "supervision_rulepack_create":
        m = args.get("manifest") if isinstance(args.get("manifest"), dict) else {}
        rules = m.get("rules") if isinstance(m.get("rules"), list) else []
        return (
            f"创建规则包：{m.get('id') or m.get('name') or '?'}"
            f"（{len(rules)} 条规则，scope={args.get('scope') or m.get('scope') or 'generic'}，project={args.get('project') or m.get('project') or '无'}）"
        )
    if name == "supervision_rulepack_remove":
        return f"删除规则包：{args.get('id')}"
    if name == "supervision_compose_rulepack":
        rules = args.get("rules") if isinstance(args.get("rules"), list) else []
        return f"创建组合规则包：{args.get('name') or '?'}（引用 {len(rules)} 条规则）"
    if name == "supervision_methodology_apply":
        return f"接入检查程序：{args.get('methodology')} 至项目 {args.get('project')}"
    if name == "supervision_methodology_remove":
        return f"删除方法论模板：{args.get('id')}（keep_rulepacks={bool(args.get('keep_rulepacks'))}）"
    if name == "supervision_agent_hooks":
        action = args.get("action") or "status"
        if action == "status":
            return None
        default_agent = (current_client_agent() or "qoder") if action == "install" else "all"
        agent_sel = args.get("agent") or default_agent
        return (
            f"{'安装' if action == 'install' else '删除'} Agent 钩子配置"
            f"（scope={args.get('scope') or 'project'}，agent={agent_sel}，project={args.get('project') or '全部项目'}）"
        )
    if name == "supervision_allow_command":
        prefix = " ".join(str(x) for x in (args.get("args_prefix") or []))
        return f"放行命令：{args.get('bin')} {prefix}".rstrip() + f"（项目 {args.get('project')}）"
    if name == "supervision_waive":
        return f"登记豁免：{args.get('rule')} @ {args.get('glob')}（项目 {args.get('project')}，到期日 {args.get('expires') or '长期有效'}）"
    if name == "supervision_signoff":
        return f"人工签核：{args.get('rule')}（项目 {args.get('project')}，原因：{args.get('reason')}）"
    if name == "supervision_baseline":
        action = args.get("action") or "show"
        if action == "show":
            return None
        return f"存量基线操作：{action}（项目 {args.get('project')}{'，force=true' if args.get('force') else ''}）"
    if name == "supervision_relocate_project":
        return f"项目重定位：{args.get('project')} 改为 {args.get('path')}"
    if name == "supervision_set_paused":
        return f"{'暂停' if args.get('paused') else '启动'}监理：{args.get('project')}"
    if name == "supervision_doctor":
        if not args.get("fix"):
            return None
        return f"诊断并安装缺失的运行环境（doctor fix：{args.get('project') or '全部项目'}）"
    if name == "supervision_demo":
        return "生成示例工作区：supervision demo，仅写入平台目录 ~/.supervision/demo"
    if name == "supervision_config":
        if args.get("text") is None:
            return None
        return "修改全局配置 ~/.supervision/config.toml"
    return None


for _tool in TOOL_DEFS:
    if _tool["name"] in APPROVAL_TOOL_NAMES:
        _schema = _tool.setdefault("inputSchema", {"type": "object", "properties": {}})
        _props = _schema.setdefault("properties", {})
        _props["approval_id"] = {
            "type": "string",
            "description": "写操作审批 id：写操作先不带该参数调用，平台挂起并返回 needs_approval 与 approval_id；用户允许后由平台直接执行（无需重试）。若仍带同一 id 以相同参数重试，只返回已记录的结果，不重复执行，每个 id 仅消费一次",
        }
        _tool["description"] = _tool["description"] + _APPROVAL_SUFFIX


MCP_INSTRUCTIONS = (
    "Project Supervision 监理平台规则（MCP）："
    "0) 自动监理（硬规则，无需用户手动执行检查）：每次写入或修改项目文件后，必须立即调用 supervision_check。"
    "另有自动通道作为兜底：Agent 钩子（可用 supervision_agent_hooks 查看或安装）在每次写入后自动回传拦截项，拦截未清零时不允许结束回复；"
    "supervision_status 会先对有变更的项目自动补检；看板与守护进程持续监听文件变更。"
    "存在未豁免的 block 时，必须按 findings[].fix 继续修复；清零前不得把未检查或有拦截的改动描述为已完成或可交付。"
    "1) 先调用 supervision_status 查看各项目与通道状态（结果自动刷新）；需要全量结果时调用 supervision_check。"
    "2) 修复严格按 findings[].fix 执行。存在未豁免的 block（severity=block,status=fail）时，不得声称可出包或可发布。"
    "3) 出口是否放行以 supervision gate 的 ok 字段与退出码为准（CLI `supervision gate --verify-only --stage pack|release|export`）；check 通过不等于 gate 通过。"
    "3b) supervision_status（项目行）与 supervision_check 的返回值若含 pending_nudges（用户在看板点击「督促 AI 修复」生成的条目），必须优先按每条 fix 立即修复并调用 supervision_check，直到 pending_nudges 清空，对应 finding 消失后由平台自动消除；不得忽略用户督促。"
    "4) 人工确认（review）项必须完成人工签核（supervision_signoff 或 CLI `supervision signoff`）；不得用 waive 掩盖 block。豁免需负责人与原因，到期日可设为具体日期或长期有效，由用户决定。"
    "5) 方法论模板通过 supervision_methodology_apply 接入，只写缺失文件、不覆盖已有内容；规则包与方法论的绑定为配置即加载。"
    "5b) 新建或导入规则包、方法论时，需自行判断层级并在调用参数中声明。仅供单个项目使用的检查（该项目自身的文档、脚本、命令）传 scope:\"project\" 与 project:\"<项目id>\"；项目级只属于该项目，其它项目不能绑定、不能引用其规则。跨项目可复用的通用规则（命名、禁用词、体积、文档链接等）传 scope:\"generic\"，缺省即通用级。supervision_rulepack_create、supervision_import_rulepack、supervision_import_methodology 均接受 scope 与 project 参数，也可写入 manifest 的 scope/project 字段。"
    "5c) 接通后的主动引导：先调用 supervision_status 确认项目情况。对已登记但未绑定任何规则包或方法论的项目，以及用户要求为某项目启用监理的情况，主动向用户提议建立监理门禁规则。按项目类型给出 2-3 条具体建议，可选范围为通用规则包（common.anti-patterns / prd.docs / art.pixel-basics 等）、整套方法论（steel-frame / game-engineering-methodology）、或为该项目新建项目级规则包，清单与选用依据见仓库 docs/rules-catalog.md 与 README。每条建议说明检查内容、级别为拦截或提醒，并说明层级为通用级（任何项目可绑）或项目级（只属于项目 <id>）。先征询用户意见，同意后执行 import/create/attach；单次建议不超过 2-3 条。"
    "5d) 向用户提及规则包或方法论时，必须同时说明其层级，例如「《common.anti-patterns》是通用级」「《my-app.checks》是项目级，只属于 my-app」。工具返回值中的 scope_label 字段即「通用级」或「项目级」，可直接复述。"
    "5e) 写操作审批（平台强制，看板确认）：所有写操作工具（登记或删除项目、绑定、导入或创建或组合或删除规则包与方法论、安装或删除钩子、放行命令、豁免、签核、修改基线、重定位、启停、demo、doctor fix、修改全局配置）在未携带有效 approval_id 时不会执行，平台返回 needs_approval=true、approval_id 与 approval（含 summary）。将该请求摘要（格式：AI 请求：<summary>）告知用户，请用户在看板首页（http://127.0.0.1:9211/）的确认条选择「允许」或「拒绝」；未打开看板时可请用户运行 supervision approvals allow <id>。用户允许后，平台立即按原参数执行该操作并记录结果：无需再次调用本工具，可调用 supervision_status 等只读工具确认结果；若仍带同一 approval_id 以相同参数重试，返回已记录的结果而不重复执行（每个 approval_id 一次性消费）。用户尚未允许前不得把该操作描述为已完成或成功。不得伪造或复用 approval_id。只读工具（status、check、report、gate、各 list、brief、guidance、journal、insights）不需审批。不得自行扫描磁盘，也不得将用户未提及的目录登记为项目。"
    "5f) 更新已有的规则包或方法论（id 表示身份，version 表示版本；不新建 id、不先删除）：先调用 supervision_rulepack_list 或 supervision_methodology_list 确认现有 id 与 version。修改已有内容时保持 id 不变并升 version（semver），更新内容与 fixtures，再调用 supervision_import_rulepack、supervision_rulepack_create 或 supervision_import_methodology；同一 id 重新导入会替换该 id 的旧安装副本并重新校验，已绑定的项目无需解绑，下次 check 自动使用新版，不要先执行 remove（remove 会连带解绑）。方法论的检查程序脚本已 apply 进项目：apply 只补缺失文件，新增脚本需再次 apply；修改已有脚本内容需显式更新项目内该脚本，平台不覆盖。仅在全新一套内容时使用新 id；同一 id 不保留旧版并存。"
    "6) 多通道（default 与方法论模板）项目按 lane 逐通道输出报告，报告含 lane 字段。"
    "7) 平台全部操作均可在对话中完成，用户只需说明目标，无需操作页面或命令行："
    "项目 supervision_add_project / supervision_remove_project；"
    "规则包 supervision_rulepack_list / supervision_import_rulepack / supervision_rulepack_create / supervision_rulepack_export / supervision_rulepack_remove；"
    "方法论 supervision_methodology_list / supervision_import_methodology / supervision_methodology_apply / supervision_methodology_remove；"
    "组合规则包（规则复用与调严，原「策略」并入此处）supervision_compose_rulepack；绑定 supervision_attach；"
    "检查与报告 supervision_check / supervision_report；出口 supervision_gate；"
    "豁免 supervision_waive 与签核 supervision_signoff 均需用户明确确认后才可调用；"
    "全局配置 supervision_config；跨项目洞察 supervision_insights；"
    "诊断 supervision_doctor，缺少运行环境时列出缺失项，征得用户同意后传 fix:true 安装；示例工作区 supervision_demo；"
    "启停与日志 supervision_set_paused（true 为暂停，false 为启动，暂停后文件监听不再自动检查）与 supervision_journal（读取监理日志）；"
    "存量基线 supervision_baseline（show / update / clear，update 只减不增，基线内旧问题不阻断、新增问题照常拦截）；"
    "项目目录移动或改名后用 supervision_relocate_project 重新定位登记；"
    "按需调用、不在每轮自动调用：supervision_brief 用于向用户或其他 Agent 汇总项目上下文（默认精简）；"
    "用户提出想做某类内容但不熟悉做法时（例如开发一款 RPG）用 supervision_guidance 读取指导型方法论，内容为做法指引而非检查规则；"
    "MCP 资源 supervision://projects/<id>/brief、supervision://rulepacks、supervision://methodologies 与 prompt project-review 均为按需拉取，未拉取时不占用上下文；"
    "自动监理钩子 supervision_agent_hooks（status / install / uninstall；install 未指定 agent 时只装调用方 Agent 自己所在平台的钩子，其他平台或 all 需显式传入并经用户确认）；"
    "命令白名单 supervision_allow_command：command 规则报「命令不在 commands.allow 白名单中」时，把待放行的 bin 与参数前缀告知用户，征得同意后调用。"
    "典型配置链路：supervision_import_rulepack、supervision_add_project（detect、check、hooks 默认 true；hooks 只装调用方 Agent 自己所在平台，可在返回的 hooks 字段核对）、supervision_import_methodology、supervision_attach、supervision_check、supervision_gate 依次执行。"
)


def client_config(home, client="generic"):
    """Ready-to-paste MCP client config for this installation (shared by CLI mcp-config and the web UI)."""
    pkg_root = str(Path(__file__).resolve().parent.parent)
    env = {"PYTHONPATH": pkg_root, "SUPERVISION_HOME": str(home)}
    entry = {"command": sys.executable, "args": ["-m", "supervision", "mcp"], "env": env}
    if client == "vscode":
        return {"servers": {"supervision": {"type": "stdio", **entry}}}
    return {"mcpServers": {"supervision": entry}}


def mcp_status_file(home):
    return Path(home) / "mcp-status.json"


def mcp_activity_file(home):
    return Path(home) / "mcp-activity.jsonl"


def record_mcp_activity(home, method, extra=None):
    """Heartbeat + append-only activity line so the web UI can show live MCP traffic."""
    path = mcp_status_file(home)
    data = {}
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
    except (OSError, json.JSONDecodeError):
        data = {}
    data.update(
        {"last_seen": now_iso(), "last_method": method, "count": int(data.get("count") or 0) + 1}
    )
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(path, data)
    except OSError:
        pass
    try:
        line = {"ts": now_iso(), "method": method}
        if isinstance(extra, dict):
            for k, v in extra.items():
                if v is not None:
                    line[k] = v
        act = mcp_activity_file(home)
        act.parent.mkdir(parents=True, exist_ok=True)
        with act.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        if act.stat().st_size > 256 * 1024:  # keep the tail only
            lines = act.read_text(encoding="utf-8").splitlines()[-300:]
            act.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass
    return data


def read_mcp_activity(home, limit=20):
    """Newest-first MCP activity entries ({ts, method, tool?, project?, ok?})."""
    path = mcp_activity_file(home)
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-max(1, int(limit)):]:
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            out.append(item)
    out.reverse()
    return out


def mcp_status(home, window_sec=300):
    """{connected, last_seen, last_method, count} — connected = activity within window_sec."""
    import datetime as _dt

    path = mcp_status_file(home)
    data = {}
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
    except (OSError, json.JSONDecodeError):
        data = {}
    last_seen = data.get("last_seen")
    connected = False
    if isinstance(last_seen, str):
        try:
            seen = _dt.datetime.strptime(last_seen, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=_dt.timezone.utc
            )
            connected = (_dt.datetime.now(_dt.timezone.utc) - seen).total_seconds() <= window_sec
        except ValueError:
            connected = False
    return {
        "connected": connected,
        "last_seen": last_seen,
        "last_method": data.get("last_method"),
        "count": int(data.get("count") or 0),
        "window_sec": window_sec,
    }


class MethodNotFound(Exception):
    pass


def _entry_for(home, key):
    if not key:
        return None
    return find_project_entry(load_registry(home), key)


def _scope_label(scope):
    return "通用级" if scope == "generic" else "项目级"


# 调用方 Agent 身份：由 MCP initialize 的 clientInfo（以及进程环境变量）识别，
# 用于 supervision_agent_hooks install 未指定 agent 时只安装调用方自己所在平台的钩子。
_CLIENT_INFO = {"name": "", "title": "", "agent": ""}


def _agent_from_client_text(text):
    t = str(text or "").lower()
    for key, agent in (
        ("qoder", "qoder"),
        ("claude", "claude"),
        ("trae", "trae"),
        ("codex", "codex"),
        ("workbuddy", "workbuddy"),
        ("codebuddy", "workbuddy"),
    ):
        if key in t:
            return agent
    return ""


def _env_agent_hint():
    env = os.environ
    if env.get("CLAUDECODE") or env.get("CLAUDE_CODE_ENTRYPOINT"):
        return "claude"
    for key in env:
        kl = key.lower()
        if kl.startswith("qoder"):
            return "qoder"
        if kl.startswith("trae"):
            return "trae"
        if kl.startswith("codex"):
            return "codex"
        if kl.startswith("workbuddy") or kl.startswith("codebuddy"):
            return "workbuddy"
    return ""


def current_client_agent():
    """Agent platform of the MCP caller (qoder / claude / workbuddy / trae / codex) or ''."""
    return _CLIENT_INFO.get("agent") or _env_agent_hint() or ""


def call_tool(home, name, args):
    """Execute one tool; always returns a JSON-serializable payload (never raises)."""
    args = args if isinstance(args, dict) else {}
    try:
        if name in APPROVAL_TOOL_NAMES and approvals.enabled():
            summary = approval_summary(name, args)
            if summary is not None:
                gate = approvals.check_or_request(home, name, args, summary)
                state = gate["state"]
                if state != "ok":
                    req = gate.get("request")
                    payload = {"ok": False, "needs_approval": True, "executed": False}
                    if isinstance(req, dict):
                        payload["approval_id"] = req.get("id")
                        payload["approval"] = approvals.public_request(req)
                    if state == "pending":
                        payload["error"] = "写操作需用户在看板点击「允许」后才执行，本次未执行"
                        payload["next"] = (
                            "请用户在看板首页 http://127.0.0.1:9211/ 的确认条选择「允许」或「拒绝」，"
                            "或在终端运行 supervision approvals allow <approval_id>。"
                            "用户选择「允许」后平台会按本次参数直接执行并记录结果，无需再次调用本工具；"
                            "之后可调用 supervision_status 查看结果。"
                        )
                    elif state == "executed":
                        res = req.get("result") if isinstance(req, dict) else None
                        res = res if isinstance(res, dict) else {}
                        stored = req.get("result_payload") if isinstance(req, dict) else None
                        note = "该审批已由平台在用户允许时执行完成，以下为记录的结果，不重复执行；如需新操作请重新发起请求"
                        if isinstance(stored, dict):
                            done = dict(stored)
                            done.update(
                                {
                                    "ok": bool(res.get("ok")),
                                    "already_executed": True,
                                    "executed": True,
                                    "approval": approvals.public_request(req),
                                    "note": note,
                                }
                            )
                            return done
                        return {
                            "ok": bool(res.get("ok")),
                            "needs_approval": False,
                            "executed": True,
                            "already_executed": True,
                            "error": note,
                            "result": {"ok": bool(res.get("ok")), "summary": res.get("summary") or ""},
                            "approval": approvals.public_request(req),
                        }
                    elif state == "denied":
                        payload["error"] = "用户在看板拒绝了该操作，本次未执行"
                    elif state == "mismatch":
                        payload["error"] = "approval_id 与本次操作不匹配（参数不一致）：请重新不带 approval_id 调用，发起新的审批"
                    elif state == "consumed":
                        payload["error"] = "该 approval_id 已使用（一次性消费）：请重新发起审批"
                    elif state == "expired":
                        payload["error"] = "该审批已过期（默认 15 分钟）：请重新不带 approval_id 调用以发起审批"
                    else:
                        payload["error"] = "approval_id 不存在或已失效：请重新不带 approval_id 调用以发起审批"
                    return payload
                args = {k: v for k, v in args.items() if k != "approval_id"}
        if name == "supervision_status":
            from .autocheck import ensure_fresh

            key = args.get("project")
            checked_now = []
            if key:
                entry = _entry_for(home, key)
                if entry is None:
                    return {"ok": False, "error": f"未找到项目：{key}"}
                res = ensure_fresh(home, entry, trigger="status")
                if res.get("checked") and not res.get("error"):
                    checked_now.append(entry["id"])
                rows = [r for r in project_rows(home) if r["id"] == entry["id"]]
                return {"ok": True, "project": rows[0] if rows else None, "projects": rows, "auto_checked": checked_now}
            for e in load_registry(home).get("projects", []):
                res = ensure_fresh(home, e, trigger="status")
                if res.get("checked") and not res.get("error"):
                    checked_now.append(e["id"])
            rows = project_rows(home)
            return {"ok": True, "projects": rows, "auto_checked": checked_now}

        if name == "supervision_check":
            key = args.get("project")
            if not key:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, key)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{key}"}
            override = args.get("rulepacks") if isinstance(args.get("rulepacks"), list) else None
            lane = args.get("lane") if isinstance(args.get("lane"), str) and args.get("lane") else None
            _lanes, outcomes = perform_checks(home, entry, rulepacks_override=override, lane_filter=lane, trigger="mcp")
            exit_code = aggregate_exit(outcomes)
            from .state import pending_nudges

            nudges = pending_nudges(home, entry["id"])
            if len(outcomes) == 1:
                outcome = outcomes[0]
                report = outcome.report
                return {
                    "ok": outcome.exit_code != 3,
                    "project": entry["id"],
                    "exit_code": outcome.exit_code,
                    "status": report["status"],
                    "summary": report["summary"],
                    "findings": report["findings"],
                    "waived": report.get("waived", []),
                    "skipped": report.get("skipped", []),
                    "pending_nudges": nudges,
                    "manifest_hash": report["manifest_hash"],
                    "report_path": str(outcome.report_json_path) if outcome.report_json_path else None,
                }
            return {
                "ok": exit_code != 3,
                "project": entry["id"],
                "multi_lane": True,
                "exit_code": exit_code,
                "lanes": {
                    o.lane: {"status": o.report["status"], "summary": o.report["summary"], "findings": o.report["findings"], "report_path": str(o.report_json_path) if o.report_json_path else None}
                    for o in outcomes
                },
                "pending_nudges": nudges,
            }

        if name == "supervision_report":
            key = args.get("project")
            if not key:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, key)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{key}"}
            report, path = latest_report(home, entry["id"])
            if report is None:
                return {"ok": False, "error": f"项目 {entry['id']} 尚无报告，请先调用 supervision_check"}
            return {"ok": True, "project": entry["id"], "path": str(path), "report": report}

        if name == "supervision_rulepack_list":
            rows = []
            for meta in rp.list_installed(home):
                sc = rp.installed_pack_scope(home, meta)
                rows.append(
                    {
                        **meta,
                        "scope": sc["scope"],
                        "project": sc["project"],
                        "scope_label": _scope_label(sc["scope"]),
                    }
                )
            return {"ok": True, "packs": rows}

        if name == "supervision_methodology_list":
            from . import methodology as meth

            rows = []
            for row in meth.list_methodologies(home):
                rows.append({**row, "scope_label": _scope_label(row.get("scope"))})
            return {"ok": True, "methodologies": rows}

        if name == "supervision_methodology_apply":
            from . import methodology as meth

            mid = args.get("methodology")
            project = args.get("project")
            if not mid or not project:
                return {"ok": False, "error": "需要 methodology 与 project"}
            raw = Path(project).expanduser()
            if raw.is_dir():
                root = raw.resolve()
            else:
                entry = _entry_for(home, project)
                if entry is None:
                    return {"ok": False, "error": f"未找到项目：{project}"}
                root = Path(entry["path"]).resolve()
            actions = meth.apply_methodology(home, mid, root)
            return {"ok": True, "actions": actions}

        if name == "supervision_add_project":

            from .config import project_config_path, write_json_atomic
            from .service import add_project

            p = args.get("path")
            if not isinstance(p, str) or not p.strip():
                return {"ok": False, "error": "缺少参数 path（项目目录绝对路径）"}
            rulepacks = args.get("rulepacks") if isinstance(args.get("rulepacks"), list) else None
            created, entry = add_project(
                home,
                p.strip(),
                project_id=args.get("id") if isinstance(args.get("id"), str) else None,
                name=args.get("name") if isinstance(args.get("name"), str) and args.get("name").strip() else None,
                rulepacks=rulepacks,
            )
            detected = None
            config_written = None
            if args.get("detect", True):
                from .workflow import detect_project_config

                root = Path(entry["path"])
                cfg_path = project_config_path(root)
                if not cfg_path.exists():
                    cfg = detect_project_config(root)
                    cfg_path.parent.mkdir(parents=True, exist_ok=True)
                    write_json_atomic(cfg_path, cfg)
                    detected = {k: cfg[k] for k in ("assets", "docs", "source", "ignore")}
                    config_written = str(cfg_path)
            payload = {
                "ok": True,
                "created": created,
                "project": entry,
                "detected": detected,
                "config_written": config_written,
            }
            if args.get("check", True):
                try:
                    _lanes, outcomes = perform_checks(home, entry)
                    payload["exit_code"] = aggregate_exit(outcomes)
                    payload["check"] = [
                        {"lane": o.lane, "status": o.report["status"], "summary": o.report["summary"]}
                        for o in outcomes
                    ]
                except ConfigError as e:
                    payload["check_error"] = str(e)
            if args.get("hooks", True) is not False:
                # 登记即联动装钩子：MCP 登记默认只装调用方 Agent 自己所在平台（clientInfo 识别）
                from . import agenthooks

                hook_agent = current_client_agent() or "qoder"
                try:
                    hres = agenthooks.install_hooks(
                        home, project_key=entry["id"], agents=[hook_agent], scope="project"
                    )
                    installed = [t.get("path") for t in hres.get("targets", []) if t.get("installed")]
                    payload["hooks"] = {
                        "agent": hook_agent,
                        "installed": installed,
                        "next": hres.get("next") or [],
                    }
                except Exception as e:  # noqa: BLE001 — hooks are best-effort
                    payload["hooks"] = {"agent": hook_agent, "error": str(e)}
            return payload

        if name == "supervision_import_rulepack":

            p = args.get("path")
            if not isinstance(p, str) or not p.strip():
                return {"ok": False, "error": "缺少参数 path（规则包目录或 zip 路径）"}
            res = rp.import_rulepack(
                Path(p).expanduser(),
                home,
                trust_script=bool(args.get("trust_script")),
                scope=args.get("scope"),
                project=args.get("project"),
            )
            sc = rp.installed_pack_scope(home, res["pack"])
            return {
                "ok": True,
                "pack": {
                    **res["pack"],
                    "scope": sc["scope"],
                    "project": sc["project"],
                    "scope_label": _scope_label(sc["scope"]),
                },
                "fixtures": res.get("fixtures"),
                "warnings": res.get("warnings", []),
            }

        if name == "supervision_import_methodology":

            from . import methodology as meth

            p = args.get("path")
            if not isinstance(p, str) or not p.strip():
                return {"ok": False, "error": "缺少参数 path（方法论目录 / zip / md 路径）"}
            res = meth.import_methodology(
                Path(p).expanduser(),
                home,
                with_llm_review=bool(args.get("with_llm_review")),
                trust_script=bool(args.get("trust_script")),
                scope=args.get("scope"),
                project=args.get("project"),
            )
            methodology = {
                **res["methodology"],
                "scope_label": _scope_label(res["methodology"].get("scope")),
            }
            return {
                "ok": True,
                "methodology": methodology,
                "checklist": res["checklist"],
                "warnings": res.get("warnings", []),
            }

        if name == "supervision_attach":
            from .service import (
                attach_methodology,
                attach_rulepack,
                attach_strategy,
                detach_methodology,
                detach_rulepack,
                detach_strategy,
            )

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, project)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            pid = entry["id"]
            for rid in args.get("remove_rulepacks") or []:
                if isinstance(rid, str) and rid:
                    entry = detach_rulepack(home, pid, rid)
            for mid in args.get("remove_methodologies") or []:
                if isinstance(mid, str) and mid:
                    entry = detach_methodology(home, pid, mid)
            for rid in args.get("rulepacks") or []:
                if isinstance(rid, str) and rid:
                    entry = attach_rulepack(home, pid, rid)
            for mid in args.get("methodologies") or []:
                if isinstance(mid, str) and mid:
                    entry = attach_methodology(home, pid, mid)
            # 旧版遗留参数（不再推荐）：strategies / remove_strategies 仍兼容
            for sid in args.get("remove_strategies") or []:
                if isinstance(sid, str) and sid:
                    entry = detach_strategy(home, pid, sid)
            for sid in args.get("strategies") or []:
                if isinstance(sid, str) and sid:
                    entry = attach_strategy(home, pid, sid)
            return {
                "ok": True,
                "project": pid,
                "rulepacks": list(entry.get("rulepacks") or []),
                "methodologies": list(entry.get("methodologies") or []),
                "strategies": list(entry.get("strategies") or []),
            }

        if name == "supervision_gate":

            from . import strategies as strat
            from .config import load_project_config
            from .gate import run_gate_lanes

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, project)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            stage = args.get("stage") if args.get("stage") in ("pack", "release", "export") else "pack"
            lane = args.get("lane") if isinstance(args.get("lane"), str) and args.get("lane") else None
            root = Path(entry["path"])
            config = load_project_config(root)
            lanes = strat.resolve_lanes(home, entry, config, lane_filter=lane)
            require_review = args.get("require_review") if isinstance(args.get("require_review"), bool) else None
            result = run_gate_lanes(
                home,
                entry,
                root,
                config,
                lanes,
                stage=stage,
                verify_only=True,
                require_review=require_review,
                lane_filter=lane,
            )
            return result.payload

        if name == "supervision_waive":
            from .state import add_waiver, waiver_status

            project = args.get("project")
            entry = _entry_for(home, project) if project else None
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            try:
                waiver = add_waiver(
                    home,
                    entry["id"],
                    args.get("rule", ""),
                    args.get("glob", ""),
                    args.get("reason", ""),
                    args.get("expires", ""),
                    owner=args.get("owner", "") or "",
                )
            except ValueError as e:
                return {"ok": False, "error": f"豁免参数非法：{e}"}
            status, days = waiver_status(waiver)
            return {"ok": True, "waiver": waiver, "status": status, "days": days}

        if name == "supervision_signoff":
            from .state import add_signoff, load_state, signoff_status

            project = args.get("project")
            entry = _entry_for(home, project) if project else None
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            state = load_state(home, entry["id"])
            try:
                signoff = add_signoff(
                    home,
                    entry["id"],
                    args.get("rule", ""),
                    args.get("glob", "") or "**/*",
                    args.get("reason", ""),
                    owner=args.get("owner", "") or "",
                    expires=(args.get("expires") or "").strip() or None,
                    manifest_hash=state.get("manifest_hash") if state else None,
                )
            except ValueError as e:
                return {"ok": False, "error": f"签核参数非法：{e}"}
            status, days = signoff_status(signoff)
            return {"ok": True, "signoff": signoff, "status": status, "days": days}

        if name == "supervision_remove_project":
            from .service import remove_project

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            entry, removed_state = remove_project(home, project)
            return {"ok": True, "removed": entry, "removed_state": removed_state}

        if name == "supervision_doctor":
            from .doctor import run_doctor

            key = args.get("project") if isinstance(args.get("project"), str) and args.get("project") else None
            fix_res = None
            if args.get("fix"):
                from . import envcheck

                fix_res = envcheck.install_missing(home)
            payload = {"ok": True, **run_doctor(home, project_key=key)}
            if fix_res is not None:
                payload["env_fix"] = fix_res
            return payload

        if name == "supervision_insights":
            from . import insights as ins

            return {"ok": True, **ins.build_insights(home)}

        if name == "supervision_demo":
            from .demo import run_demo

            return run_demo(home)

        if name == "supervision_config":
            from .config import config_path, load_config_text, parse_toml_text, validate_toml_text, write_text_atomic

            text = args.get("text")
            if text is None:
                cur_text, existed = load_config_text(home)
                parsed, errors = parse_toml_text(cur_text) if existed else ({}, [])
                return {
                    "ok": True,
                    "path": str(config_path(home)),
                    "exists": existed,
                    "text": cur_text,
                    "parsed": parsed,
                    "errors": errors,
                }
            if not isinstance(text, str):
                return {"ok": False, "error": "text 必须是字符串"}
            errors = validate_toml_text(text)
            if errors:
                return {"ok": False, "error": "配置有语法问题：" + "；".join(errors), "errors": errors}
            p = config_path(home)
            p.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomic(p, text)
            parsed, _ = parse_toml_text(text)
            return {"ok": True, "path": str(p), "parsed": parsed}

        if name == "supervision_strategy_list":
            from . import strategies as strat

            return {"ok": True, "strategies": [strat.strategy_summary(x) for x in strat.list_strategies(home)]}

        if name == "supervision_strategy_save":
            from . import strategies as strat

            sid = args.get("id")
            if not isinstance(sid, str) or not sid.strip():
                return {"ok": False, "error": "缺少参数 id"}
            sid = sid.strip()
            try:
                existing = strat.load_strategy(home, sid)
            except ConfigError:
                existing = None
            spec = dict(existing) if existing else {"schema": "strategy/v0", "id": sid}
            if args.get("name"):
                spec["name"] = str(args["name"]).strip()
            if args.get("description") is not None:
                spec["description"] = str(args.get("description") or "")
            if args.get("rulepacks") is not None:
                rps = args["rulepacks"]
                if not isinstance(rps, list) or not all(isinstance(x, str) and x for x in rps):
                    return {"ok": False, "error": "rulepacks 必须是字符串数组"}
                spec["rulepacks"] = list(rps)
            if args.get("severity_overrides") is not None:
                ov = args["severity_overrides"]
                if not isinstance(ov, dict):
                    return {"ok": False, "error": "severity_overrides 必须是 {rule_id: block|warn|review} 对象"}
                merged = dict(spec.get("severity_overrides") or {})
                merged.update(ov)
                spec["severity_overrides"] = merged
            if args.get("require_review") is not None:
                rr = args["require_review"]
                gate_p = dict(spec.get("gate") or {})
                if rr is True or rr == "all":
                    gate_p["require_review"] = True
                elif rr is False or rr in ("none", "off", "false", "no"):
                    gate_p.pop("require_review", None)
                elif isinstance(rr, list):
                    gate_p["require_review"] = [str(x).strip() for x in rr if str(x).strip()]
                elif isinstance(rr, str):
                    gate_p["require_review"] = [x.strip() for x in rr.split(",") if x.strip()]
                else:
                    return {"ok": False, "error": "require_review 必须为 true、false 或阶段数组"}
                if gate_p:
                    spec["gate"] = gate_p
                else:
                    spec.pop("gate", None)
            spec.setdefault("name", sid)
            path = strat.save_strategy(home, spec)
            return {"ok": True, "path": str(path), "strategy": spec}

        if name == "supervision_strategy_remove":
            from . import strategies as strat

            sid = args.get("id")
            if not isinstance(sid, str) or not sid.strip():
                return {"ok": False, "error": "缺少参数 id"}
            return {"ok": True, "removed": strat.delete_strategy(home, sid.strip()), "id": sid.strip()}

        if name == "supervision_compose_rulepack":
            from . import rulepack as _rp

            try:
                res = _rp.compose_rulepack(
                    home,
                    name=args.get("name") if isinstance(args.get("name"), str) else "",
                    description=args.get("description") if isinstance(args.get("description"), str) else "",
                    rules=args.get("rules") if isinstance(args.get("rules"), list) else [],
                    require_review=args.get("require_review"),
                )
            except _rp.PackError as e:
                return {"ok": False, "error": "；".join(str(x) for x in e.errors)}
            sc = rp.installed_pack_scope(home, res["pack"])
            return {
                "ok": True,
                "pack": {**res["pack"], "scope": sc["scope"], "project": sc["project"], "scope_label": _scope_label(sc["scope"])},
                "manifest": res["manifest"],
            }

        if name == "supervision_rulepack_create":
            import shutil as _shutil
            import tempfile as _tempfile

            manifest = args.get("manifest")
            if not isinstance(manifest, dict):
                return {"ok": False, "error": "缺少参数 manifest（rulepack.json 对象）"}
            manifest = dict(manifest)
            override = rp.scope_override(args.get("scope"), args.get("project"))
            if override is not None:
                manifest["scope"] = override["scope"]
                if override["scope"] == "project":
                    manifest["project"] = override["project"]
                else:
                    manifest.pop("project", None)
            fixtures = args.get("fixtures") if isinstance(args.get("fixtures"), dict) else {}
            tmp = Path(_tempfile.mkdtemp(prefix="supervision-mcp-pack-"))
            try:
                (tmp / "rulepack.json").write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                for bucket in ("good", "bad"):
                    files = fixtures.get(bucket) or {}
                    if not isinstance(files, dict):
                        return {"ok": False, "error": f"fixtures.{bucket} 必须是 {{路径: 文本}} 对象"}
                    for rel, content in files.items():
                        rel_s = str(rel).replace("\\", "/").lstrip("/")
                        segs = [seg for seg in rel_s.split("/") if seg and seg != "."]
                        if not segs or ".." in segs:
                            return {"ok": False, "error": f"fixtures.{bucket} 路径非法：{rel}"}
                        target = tmp / "fixtures" / bucket / "/".join(segs)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(str(content), encoding="utf-8")
                res = rp.import_rulepack(tmp, home, trust_script=bool(args.get("trust_script")))
            finally:
                _shutil.rmtree(tmp, ignore_errors=True)
            sc = rp.installed_pack_scope(home, res["pack"])
            return {
                "ok": True,
                "pack": {
                    **res["pack"],
                    "scope": sc["scope"],
                    "project": sc["project"],
                    "scope_label": _scope_label(sc["scope"]),
                },
                "fixtures": res.get("fixtures"),
                "warnings": res.get("warnings", []),
            }

        if name == "supervision_rulepack_export":
            pid = args.get("id")
            if not isinstance(pid, str) or not pid.strip():
                return {"ok": False, "error": "缺少参数 id"}
            out = args.get("out")
            out_path = (
                Path(str(out)).expanduser()
                if isinstance(out, str) and out.strip()
                else home / "exports" / f"{pid.strip()}.zip"
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            path = rp.export_rulepack(pid.strip(), home, out=out_path)
            return {"ok": True, "path": str(path)}

        if name == "supervision_rulepack_remove":
            pid = args.get("id")
            if not isinstance(pid, str) or not pid.strip():
                return {"ok": False, "error": "缺少参数 id"}
            removed = rp.remove_pack(home, pid.strip())
            return {"ok": True, **removed}

        if name == "supervision_methodology_remove":
            from . import methodology as meth

            mid = args.get("id")
            if not isinstance(mid, str) or not mid.strip():
                return {"ok": False, "error": "缺少参数 id"}
            res = meth.remove_methodology(home, mid.strip(), keep_rulepacks=bool(args.get("keep_rulepacks")))
            return {"ok": True, **res}

        if name == "supervision_set_paused":
            from .service import set_paused

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            if "paused" not in args:
                return {"ok": False, "error": "缺少参数 paused（true=暂停 / false=启动）"}
            entry = set_paused(home, project, bool(args.get("paused")))
            return {"ok": True, "project": entry["id"], "paused": bool(entry.get("paused"))}

        if name == "supervision_journal":
            from .state import journal_read

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, project)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            try:
                limit = int(args.get("limit") or 50)
            except (TypeError, ValueError):
                limit = 50
            return {
                "ok": True,
                "project": entry["id"],
                "entries": journal_read(home, entry["id"], limit=max(1, limit)),
            }

        if name == "supervision_agent_hooks":
            from . import agenthooks

            action = str(args.get("action") or "status").strip()
            if action == "status":
                return agenthooks.hooks_status(home)
            if action not in ("install", "uninstall"):
                return {"ok": False, "error": "action 必须是 status / install / uninstall"}
            scope = "global" if args.get("scope") == "global" else "project"
            fn = agenthooks.install_hooks if action == "install" else agenthooks.uninstall_hooks
            # install 未指定平台时只装调用方 Agent 自己所在平台；uninstall 默认清理全部平台
            default_agent = (current_client_agent() or "qoder") if action == "install" else "all"
            res = fn(
                home,
                project_key=args.get("project") if scope == "project" else None,
                agents=args.get("agent") or default_agent,
                scope=scope,
            )
            return res

        if name == "supervision_baseline":
            from .service import baseline_info, clear_baseline, update_baseline

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, project)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            action = args.get("action") or "show"
            if action == "show":
                return {"ok": True, **baseline_info(home, entry["id"])}
            if action == "update":
                return {"ok": True, **update_baseline(home, entry["id"], force=bool(args.get("force")))}
            if action == "clear":
                return {"ok": True, **clear_baseline(home, entry["id"])}
            return {"ok": False, "error": "action 必须是 show / update / clear"}

        if name == "supervision_relocate_project":
            from .service import relocate_project

            project = args.get("project")
            path = args.get("path")
            if not project or not isinstance(path, str) or not path.strip():
                return {"ok": False, "error": "需要 project 与 path（项目新目录）"}
            entry, changed = relocate_project(home, project, path.strip())
            return {"ok": True, "project": entry["id"], "path": entry["path"], "changed": changed}

        if name == "supervision_guidance":
            from . import methodology as meth

            mid = args.get("id")
            if mid:
                return {
                    "ok": True,
                    **meth.read_guidance(
                        home,
                        str(mid),
                        file=args.get("file"),
                        full=bool(args.get("full")),
                        max_chars=args.get("max_chars", 6000),
                        offset=args.get("offset", 0),
                    ),
                }
            rows = meth.search_guidance(home, args.get("query"))
            return {
                "ok": True,
                "query": args.get("query") or "",
                "count": len(rows),
                "guidance": rows,
                "hint": "读取内容：supervision_guidance {id: \"...\"}，可加 file 只读其中一篇，或 full 读取全文",
            }

        if name == "supervision_brief":
            from .service import build_brief

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, project)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            return {"ok": True, **build_brief(home, entry["id"], full=bool(args.get("full")))}

        if name == "supervision_allow_command":
            from .service import allow_project_command

            project = args.get("project")
            if not project:
                return {"ok": False, "error": "缺少参数 project"}
            entry = _entry_for(home, project)
            if entry is None:
                return {"ok": False, "error": f"未找到项目：{project}"}
            if not isinstance(args.get("bin"), str) or not args.get("bin").strip():
                return {"ok": False, "error": "缺少参数 bin（可执行文件名，如 python3 / pytest / npm）"}
            res = allow_project_command(
                home,
                entry,
                args.get("bin"),
                args.get("args_prefix") if isinstance(args.get("args_prefix"), list) else [],
            )
            return {"ok": True, **res}

        return {"ok": False, "error": f"未知工具：{name}"}
    except (ConfigError, PackError, ValueError) as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001 — MCP tools must never crash the server
        return {"ok": False, "error": f"内部错误：{type(e).__name__}: {e}"}



def _result_summary(payload):
    """Short human-readable summary of an executed write result (kept in the approval record)."""
    if not isinstance(payload, dict):
        return ""
    if payload.get("ok") is False:
        return str(payload.get("error") or payload.get("check_error") or "执行未成功")[:200]
    bits = []
    proj = payload.get("project")
    pid = proj.get("id") if isinstance(proj, dict) else (proj if isinstance(proj, str) else None)
    if pid:
        bits.append(f"项目 {pid}")
    if payload.get("created") is True:
        bits.append("新建")
    if payload.get("removed_state") is True or payload.get("removed") is True:
        bits.append("已删除登记")
    for key, label in (("rulepacks", "绑定规则包"), ("methodologies", "绑定方法论")):
        val = payload.get(key)
        if isinstance(val, list) and val:
            names = [str(x.get("id") or x.get("name")) if isinstance(x, dict) else str(x) for x in val[:4]]
            bits.append(f"{label} " + "、".join(names))
    if isinstance(payload.get("name"), str) and payload["name"]:
        bits.append(str(payload["name"])[:60])
    return ("执行成功" + ("：" + "，".join(bits) if bits else ""))[:200]


def execute_approval(home, approval_id):
    """User allowed a pending request: execute the recorded call now with the stored args.

    Returns (ok, payload). Idempotent: an already-executed approval returns its recorded
    result and never runs twice. Only requests in `approved` state are executed.
    """
    aid = str(approval_id or "").strip()
    req = approvals.get_request(home, aid)
    if not isinstance(req, dict):
        return False, {"ok": False, "error": "审批请求不存在或已过期"}
    status = req.get("status")
    if status == "consumed" and isinstance(req.get("result"), dict):
        res = req.get("result") or {}
        ok = bool(res.get("ok"))
        out = {"ok": ok, "already_executed": True, "executed": True, "approval": approvals.public_request(req)}
        stored = req.get("result_payload")
        if isinstance(stored, dict):
            merged = dict(stored)
            merged.update(out)
            return ok, merged
        out["summary"] = res.get("summary") or ""
        return ok, out
    if status != "approved":
        reason = {
            "pending": "该请求尚未批准",
            "denied": "用户已拒绝该操作",
            "expired": "该审批已过期",
            "consumed": "该审批已执行过",
        }.get(status, "该请求当前不可执行")
        return False, {"ok": False, "error": reason, "approval": approvals.public_request(req)}
    args = req.get("args")
    if not isinstance(args, dict):
        return False, {
            "ok": False,
            "legacy": True,
            "error": "该请求由旧版本 AI 连接创建，平台无法代为执行；请在对应的 AI 对话中回复“继续”让它重试，或拒绝后在新的 AI 会话中重新发起该操作",
        }
    call_args = dict(args)
    call_args["approval_id"] = aid
    payload = call_tool(home, req.get("tool"), call_args)
    ok = bool(isinstance(payload, dict) and payload.get("ok"))
    stored = None
    if isinstance(payload, dict):
        try:
            if len(json.dumps(payload, ensure_ascii=False, default=str)) <= 24000:
                stored = payload
        except (TypeError, ValueError):
            stored = None
        if stored is None:
            stored = {"ok": ok, "error": payload.get("error"), "summary": _result_summary(payload)}
    approvals.mark_executed(home, aid, ok, _result_summary(payload), stored)
    return ok, payload


def handle_request(home, method, params):
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        ci = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
        cname = str(ci.get("name") or "")
        ctitle = str(ci.get("title") or "")
        _CLIENT_INFO.update(
            {"name": cname, "title": ctitle, "agent": _agent_from_client_text(cname + " " + ctitle)}
        )
        try:
            record_mcp_activity(home, "initialize", {"client": cname} if cname else None)
        except Exception:  # noqa: BLE001
            pass
        return {
            "protocolVersion": params.get("protocolVersion") or "2024-11-05",
            "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
            "serverInfo": {"name": "supervision", "version": __version__},
            "instructions": MCP_INSTRUCTIONS,
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOL_DEFS}
    if method == "tools/call":
        name = params.get("name")
        call_args = params.get("arguments")
        call_args = call_args if isinstance(call_args, dict) else {}
        payload = call_tool(home, name, call_args)
        try:
            record_mcp_activity(
                home,
                f"tools/call:{name}",
                {"tool": name, "project": call_args.get("project"), "ok": payload.get("ok") is not False},
            )
        except Exception:  # noqa: BLE001
            pass
        is_error = payload.get("ok") is False
        return {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": is_error,
        }
    if method == "resources/list":
        from .config import load_registry

        res = [
            {"uri": "supervision://rulepacks", "name": "rulepacks", "description": "已安装规则包清单", "mimeType": "text/markdown"},
            {"uri": "supervision://methodologies", "name": "methodologies", "description": "已导入方法论清单", "mimeType": "text/markdown"},
        ]
        for e in load_registry(home).get("projects", []):
            res.append(
                {
                    "uri": f"supervision://projects/{e['id']}/brief",
                    "name": f"{e['id']} · brief",
                    "description": "项目监理简报，按需读取，不会自动注入上下文",
                    "mimeType": "text/markdown",
                }
            )
        return {"resources": res}
    if method == "resources/read":
        uri = params.get("uri")
        text = _read_resource(home, str(uri or ""))
        if text is None:
            raise MethodNotFound(f"resource: {uri}")
        return {"contents": [{"uri": str(uri), "mimeType": "text/markdown", "text": text}]}
    if method == "prompts/list":
        return {
            "prompts": [
                {
                    "name": "project-review",
                    "description": "按监理流程处理单个项目：读取简报、修复拦截项、执行发布前验收；按需选用，不会自动注入",
                    "arguments": [{"name": "project", "description": "项目 id 或路径", "required": True}],
                }
            ]
        }
    if method == "prompts/get":
        name = params.get("name")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if name != "project-review":
            raise MethodNotFound(f"prompt: {name}")
        project = str(arguments.get("project") or "<项目>")
        text = (
            f"对项目 {project} 执行一轮监理：\n"
            "1) 调用 supervision_brief 查看当前问题与每条的修复方式；\n"
            "2) 存在拦截项时按 fix 逐条修复，改完调用 supervision_check，直到拦截清零；\n"
            "3) 不得用豁免掩盖拦截；人工确认项必须由本人签核；\n"
            "4) 交付前调用 supervision_gate 执行发布前验收，结论以其结果为准。"
        )
        return {"description": "单轮项目监理（按需选用）", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
    raise MethodNotFound(method)


def _read_resource(home, uri):
    """按需读取一个 MCP 资源（只读、按调用方请求生成；不主动推送）。"""
    if uri == "supervision://rulepacks":
        rows = []
        for meta in rp.list_installed(home):
            sc = rp.installed_pack_scope(home, meta)
            _d, manifest = rp._read_pack_manifest(home, meta)
            name = (manifest or {}).get("name") or meta.get("id")
            rows.append(f"- {meta['id']}@{meta.get('version', '')} — {name}（{meta.get('rule_count', 0)} 条规则 · {sc['scope']}）")
        return "\n".join(["# 已安装规则包"] + (rows or ["（无）"]))
    if uri == "supervision://methodologies":
        from . import methodology as meth

        rows = []
        for m in meth.list_methodologies(home):
            rows.append(
                f"- {m['id']}@{m.get('version', '')} — {m.get('name', '')}"
                f"（门禁 {m.get('gate_count', 0)} · 红线 {m.get('redline_count', 0)} · {m.get('scope', 'generic')}）"
            )
        return "\n".join(["# 已导入方法论"] + (rows or ["（无）"]))
    if uri.startswith("supervision://projects/") and uri.endswith("/brief"):
        pid = uri[len("supervision://projects/"):-len("/brief")]
        from .config import load_registry

        if not any(e.get("id") == pid for e in load_registry(home).get("projects", [])):
            return None
        from .service import build_brief

        return build_brief(home, pid)["text"]
    return None


def serve_stdio(home=None, stdin=None, stdout=None):
    """Blocking stdio JSON-RPC loop. Returns when stdin closes."""
    home = home or get_home()
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(msg, dict):
            continue
        msg_id = msg.get("id")
        if msg_id is None:
            continue  # notifications (e.g. notifications/initialized) need no reply
        method = msg.get("method")
        try:
            result = handle_request(home, method, msg.get("params") or {})
            resp = {"jsonrpc": "2.0", "id": msg_id, "result": result}
        except MethodNotFound:
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except Exception as e:  # noqa: BLE001
            resp = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"},
            }
        stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        stdout.flush()
    return 0
