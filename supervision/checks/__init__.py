"""Builtin atom registry (Rulepack v0 §4.3)."""

from . import (
    asset_refs,
    exists,
    file_size,
    forbidden_regex,
    glob_count,
    json_schema,
    manifest_refs,
    naming,
    png_palette,
    png_size,
    text_contains,
)
from .base import CheckContext, Issue, RuleError

REGISTRY = {
    "naming": naming.run,
    "forbidden_regex": forbidden_regex.run,
    "exists": exists.run,
    "file_size": file_size.run,
    "png_size": png_size.run,
    "asset_refs": asset_refs.run,
    "json_schema": json_schema.run,
    "png_palette": png_palette.run,
    "glob_count": glob_count.run,
    "manifest_refs": manifest_refs.run,
    "text_contains": text_contains.run,
}

__all__ = ["REGISTRY", "CheckContext", "Issue", "RuleError", "get_atom"]


def get_atom(check_type):
    return REGISTRY.get(check_type)
