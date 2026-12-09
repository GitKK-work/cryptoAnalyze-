"""Render a ReportContext to standalone HTML."""

from __future__ import annotations

import html

from crypto_analyze.contracts import ReportContext
from crypto_analyze.reports.markdown import render_markdown


def render_html(ctx: ReportContext) -> str:
    """Wrap the Markdown report in a minimal HTML document.

    Markdown headers/bullets are converted to HTML line-by-line so the same
    10 sections and the data-missing notice appear identically.
    """
    md = render_markdown(ctx)
    body_lines: list[str] = []
    for line in md.splitlines():
        stripped = line.strip()
        if not stripped:
            body_lines.append("")
            continue
        if stripped.startswith("# "):
            body_lines.append(f"<h1>{html.escape(stripped[2:])}</h1>")
        elif stripped.startswith("## "):
            body_lines.append(f"<h2>{html.escape(stripped[3:])}</h2>")
        elif stripped.startswith("> "):
            body_lines.append(f"<blockquote>{html.escape(stripped[2:])}</blockquote>")
        elif stripped.startswith("- "):
            body_lines.append(f"<li>{html.escape(stripped[2:])}</li>")
        else:
            body_lines.append(f"<p>{html.escape(stripped)}</p>")

    symbol = html.escape(str(ctx.token.get("symbol", "?")))
    body = "\n".join(body_lines)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{symbol} 分析报告</title>\n"
        "<style>body{font-family:system-ui,sans-serif;max-width:820px;margin:2rem auto;"
        "line-height:1.6;padding:0 1rem}blockquote{background:#fff3cd;padding:.5rem 1rem;"
        "border-left:4px solid #e0a800}h2{margin-top:1.5rem;border-bottom:1px solid #eee}</style>\n"
        "</head>\n<body>\n"
        f"{body}\n"
        "</body>\n</html>\n"
    )
