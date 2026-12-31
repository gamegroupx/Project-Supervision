"""Platform config: ~/.supervision layout, projects.json registry, project.json reader.

`SUPERVISION_HOME` env var overrides the default ~/.supervision (used by tests).
"""

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import jsonschema_mini
from .snapshot import effective_ignores


class ConfigError(Exception):
    """Usage/config error -> CLI exit code 2."""


def get_home():
    env = os.environ.get("SUPERVISION_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return Path.home() / ".supervision"


def registry_file(home=None):
    return (home or get_home()) / "projects.json"


def packs_dir(home=None):
    return (home or get_home()) / "rulepacks"


def packs_index_file(home=None):
    return packs_dir(home) / "index.json"


def project_state_dir(home, project_id):
    return home / "projects" / project_id


def reports_dir(home, project_id, lane=None):
    base = project_state_dir(home, project_id)
    if lane and lane != "default":
        base = base / "lanes" / lane
    return base / "reports"


def write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_text_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- registry


def load_registry(home=None):
    path = registry_file(home)
    if not path.exists():
        return {"projects": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        backup = path.with_name(f"projects.json.corrupt-{int(time.time())}")
        try:
            path.replace(backup)
        except OSError:
            pass
        raise ConfigError(
            f"项目注册表损坏，已备份为 {backup.name}，修复后重试：{e}"
        ) from None
    if not isinstance(data, dict) or not isinstance(data.get("projects", []), list):
        raise ConfigError("项目注册表格式错误：应为 {\"projects\": [...]}")
    data.setdefault("projects", [])
    return data


def save_registry(registry, home=None):
    write_json_atomic(registry_file(home), registry)


def slugify_id(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "project"


def find_project_entry(registry, key):
    """Match a registered project by id, or by path (resolved)."""
    key_path = None
    if key:
        try:
            p = Path(key).expanduser()
            if p.exists() or os.sep in key or key.startswith("."):
                key_path = str(p.resolve())
        except OSError:
            key_path = None
    for entry in registry.get("projects", []):
        if entry.get("id") == key:
            return entry
        if key_path and entry.get("path") == key_path:
            return entry
    return None


# ---------------------------------------------------------------- project.json

PROJECT_SCHEMA = {
    "type": "object",
    "properties": {
        "schema": {"const": "project/v0"},
        "assets": {"type": "array", "items": {"type": "string"}},
        "docs": {"type": "array", "items": {"type": "string"}},
        "source": {"type": "array", "items": {"type": "string"}},
        "ignore": {"type": "array", "items": {"type": "string"}},
        "rulepacks": {"type": "array", "items": {"type": "string"}},
        "strategies": {"type": "array", "items": {"type": "string"}},
        "methodologies": {"type": "array", "items": {"type": "string"}},
        "commands": {
            "type": "object",
            "properties": {
                "allow": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["bin"],
                        "properties": {
                            "bin": {"type": "string", "minLength": 1},
                            "args_prefix": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                }
            },
        },
        "trust": {
            "type": "object",
            "properties": {
                "scripts": {"type": "boolean"},
                "llm": {"type": "boolean"},
            },
        },
        "waivers": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["rule", "glob", "reason"],
                "properties": {
                    "rule": {"type": "string", "minLength": 1},
                    "glob": {"type": "string", "minLength": 1},
                    "reason": {"type": "string"},
                    "owner": {"type": "string"},
                    "expires": {"type": "string"},
                },
            },
        },
    },
    "additionalProperties": True,
}


@dataclass
class ProjectConfig:
    assets: list = field(default_factory=list)
    docs: list = field(default_factory=list)
    source: list = field(default_factory=list)
    ignore: list = field(default_factory=list)
    rulepacks: list = field(default_factory=list)
    strategies: list = field(default_factory=list)
    methodologies: list = field(default_factory=list)
    commands_allow: list = field(default_factory=list)
    trust_scripts: bool = False
    trust_llm: bool = False
    waivers: list = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    @property
    def effective_ignores(self):
        return effective_ignores(self.ignore)


def project_config_path(project_root):
    return Path(project_root) / ".supervision" / "project.json"


def default_project_json():
    return {
        "schema": "project/v0",
        "assets": [],
        "docs": [],
        "source": [],
        "ignore": [],
        "rulepacks": [],
        "commands": {"allow": []},
        "trust": {"scripts": False, "llm": False},
        "waivers": [],
    }


def load_project_config(project_root):
    """Read <project>/.supervision/project.json (optional). Raises ConfigError on bad shape."""
    path = project_config_path(project_root)
    if not path.exists():
        return ProjectConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        raise ConfigError(f"{path.name} 解析失败，文件：{path}，原因：{e}") from None
    errors = jsonschema_mini.validate(raw, PROJECT_SCHEMA)
    if errors:
        raise ConfigError(
            "project.json 校验失败：" + "；".join(errors) + f"，文件：{path}"
        )
    return ProjectConfig(
        assets=list(raw.get("assets", [])),
        docs=list(raw.get("docs", [])),
        source=list(raw.get("source", [])),
        ignore=list(raw.get("ignore", [])),
        rulepacks=list(raw.get("rulepacks", [])),
        strategies=list(raw.get("strategies", [])),
        methodologies=list(raw.get("methodologies", [])),
        commands_allow=list(raw.get("commands", {}).get("allow", [])),
        trust_scripts=bool(raw.get("trust", {}).get("scripts", False)),
        trust_llm=bool(raw.get("trust", {}).get("llm", False)),
        waivers=list(raw.get("waivers", [])),
        raw=raw,
    )


# ---------------------------------------------------------------- config.toml (minimal subset)

def _parse_toml_value(text):
    text = text.strip()
    if not text:
        return ""
    if text[0] in "\"'":
        quote = text[0]
        if len(text) >= 2 and text[-1] == quote:
            return text[1:-1]
        return text
    if text in ("true", "false"):
        return text == "true"
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_parse_toml_value(part) for part in inner.split(",")]
    try:
        if "." in text:
            return float(text)
        return int(text)
    except ValueError:
        return text


def config_path(home=None):
    return (home or get_home()) / "config.toml"


def parse_toml_text(text):
    """Parse the config.toml subset ([section], key = value). Returns (data, errors)."""
    data = {}
    errors = []
    section = data
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            name = stripped[1:-1].strip()
            if not name:
                errors.append(f"第 {lineno} 行：[section] 名称为空")
                continue
            section = data
            ok = True
            for part in name.split("."):
                part = part.strip()
                if part in section and not isinstance(section[part], dict):
                    errors.append(f"第 {lineno} 行：section 与已有键冲突：{name}")
                    ok = False
                    break
                section = section.setdefault(part, {})
            if not ok:
                section = {}
            continue
        if "=" in stripped:
            key, value = stripped.split("=", 1)
            key = key.strip()
            if not key:
                errors.append(f"第 {lineno} 行：缺少键名")
                continue
            v = value
            if "#" in v and v.lstrip()[:1] not in "\"'":
                v = v.split("#", 1)[0]
            section[key] = _parse_toml_value(v)
            continue
        errors.append(f"第 {lineno} 行既不是 [section] 也不是 key = value：{stripped[:40]}")
    return data, errors


def validate_toml_text(text):
    _data, errors = parse_toml_text(text)
    return errors


def _format_toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_format_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)


def dump_toml_text(data):
    """Render the config subset dict back to TOML text (comments are not preserved)."""
    lines = []
    for k, v in data.items():
        if not isinstance(v, dict):
            lines.append(f"{k} = {_format_toml_value(v)}")
    for sec, body in data.items():
        if not isinstance(body, dict):
            continue
        if lines:
            lines.append("")
        lines.append(f"[{sec}]")
        for k, v in body.items():
            if isinstance(v, dict):
                continue
            lines.append(f"{k} = {_format_toml_value(v)}")
    return "\n".join(lines) + ("\n" if lines else "")


def update_global_config(home, sections):
    """Merge section dicts into ~/.supervision/config.toml (None removes a key). Returns new data."""
    data = load_global_config(home)
    for sec, vals in sections.items():
        cur = data.get(sec)
        if not isinstance(cur, dict):
            cur = {}
            data[sec] = cur
        for k, v in vals.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
    text = dump_toml_text(data)
    errors = validate_toml_text(text)
    if errors:
        raise ConfigError("配置生成失败：" + "；".join(errors))
    path = config_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, text)
    return data


def load_global_config(home=None):
    """Tiny TOML subset reader for ~/.supervision/config.toml (stdlib-only, py3.10 safe)."""
    path = config_path(home)
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    data, _errors = parse_toml_text(text)
    return data


def load_config_text(home=None):
    """Return (text, existed) of ~/.supervision/config.toml."""
    path = config_path(home)
    if not path.exists():
        return "", False
    try:
        return path.read_text(encoding="utf-8"), True
    except OSError:
        return "", False


EXAMPLE_CONFIG_TOML = """# ~/.supervision/config.toml，所有配置项均可选
[llm]
enabled = false            # 设为 true 并配置 base_url/api_key/model 后启用 LLM 规则
protocol = "openai"        # openai | anthropic
base_url = ""
api_key = ""
model = ""
timeout_sec = 60
max_input_chars = 24000
max_calls = 4

[server]
port = 9211                # supervision serve 默认端口，仅绑定回环地址

[gate]
require_review = false     # true 表示所有阶段均要求 review 已签核；或阶段列表 ["release", "export"]

[storage]
keep_reports = 200         # 每个项目保留的历史报告数，最小值 5

[notify]
# 通知仅支持 macOS osascript，其它平台不发送；可用 --no-notify 关闭
"""


def storage_keep_reports(home=None):
    section = load_global_config(home).get("storage") or {}
    value = section.get("keep_reports", 200) if isinstance(section, dict) else 200
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = 200
    return max(5, value)
