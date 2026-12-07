"""Check Markdown files against the guide of the organization."""

from riscv_tools.markdown_style.config import RULE_NAMES, Rules, load_rules
from riscv_tools.markdown_style.core import Issue, check_markdown

__all__ = ["RULE_NAMES", "Issue", "Rules", "check_markdown", "load_rules"]
