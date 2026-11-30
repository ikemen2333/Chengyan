"""Lightweight Markdown + syntax highlighting + readable math rendering for Qt QTextBrowser."""
import html
import re
import markdown
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name, TextLexer
from .design import palette


_LATEX_SYMBOLS = {
    r'\alpha': 'α', r'\beta': 'β', r'\gamma': 'γ', r'\delta': 'δ', r'\epsilon': 'ε',
    r'\varepsilon': 'ε', r'\zeta': 'ζ', r'\eta': 'η', r'\theta': 'θ', r'\lambda': 'λ',
    r'\mu': 'μ', r'\nu': 'ν', r'\xi': 'ξ', r'\pi': 'π', r'\rho': 'ρ', r'\sigma': 'σ',
    r'\tau': 'τ', r'\phi': 'φ', r'\varphi': 'φ', r'\chi': 'χ', r'\psi': 'ψ', r'\omega': 'ω',
    r'\Gamma': 'Γ', r'\Delta': 'Δ', r'\Theta': 'Θ', r'\Lambda': 'Λ', r'\Pi': 'Π',
    r'\Sigma': 'Σ', r'\Phi': 'Φ', r'\Psi': 'Ψ', r'\Omega': 'Ω',
    r'\times': '×', r'\cdot': '·', r'\div': '÷', r'\pm': '±', r'\mp': '∓',
    r'\le': '≤', r'\leq': '≤', r'\ge': '≥', r'\geq': '≥', r'\ne': '≠', r'\neq': '≠',
    r'\approx': '≈', r'\equiv': '≡', r'\propto': '∝', r'\infty': '∞',
    r'\sum': '∑', r'\prod': '∏', r'\int': '∫', r'\partial': '∂', r'\nabla': '∇',
    r'\sqrt': '√', r'\in': '∈', r'\notin': '∉', r'\subset': '⊂', r'\subseteq': '⊆',
    r'\cup': '∪', r'\cap': '∩', r'\forall': '∀', r'\exists': '∃',
    r'\rightarrow': '→', r'\to': '→', r'\leftarrow': '←', r'\Rightarrow': '⇒',
    r'\Leftarrow': '⇐', r'\Leftrightarrow': '⇔', r'\iff': '⇔', r'\dots': '…', r'\ldots': '…',
}


def _prettify_latex(expr):
    s = expr.strip()
    for _ in range(2):
        s = re.sub(r'\\sqrt\{([^{}]+)\}', r'√(\1)', s)
        s = re.sub(r'\\text\{([^{}]+)\}', r'\1', s)
        s = re.sub(r'\\mathrm\{([^{}]+)\}', r'\1', s)
        s = re.sub(r'\\mathbf\{([^{}]+)\}', r'\1', s)
        s = re.sub(r'\\hat\{([^{}]+)\}', r'\1̂', s)
    for _ in range(2):
        s = re.sub(r'\\frac\{([^{}]+)\}\{([^{}]+)\}', r'(\1) / (\2)', s)
    for k, v in _LATEX_SYMBOLS.items():
        s = s.replace(k, v)
    s = html.escape(s)
    s = re.sub(r'\^\{([^{}]+)\}', r'<sup>\1</sup>', s)
    s = re.sub(r'\^([A-Za-z0-9+\-])', r'<sup>\1</sup>', s)
    s = re.sub(r'_\{([^{}]+)\}', r'<sub>\1</sub>', s)
    s = re.sub(r'_([A-Za-z0-9+\-])', r'<sub>\1</sub>', s)
    s = s.replace(r'\,', ' ').replace(r'\;', ' ').replace(r'\left', '').replace(r'\right', '')
    return s


def render_markdown_html(text, theme_key='cloud'):
    """Render Markdown to clean, editorial HTML with Pygments code blocks,
    clickable `codecopy:<i>` anchors, minimalist tables, and readable math.
    Returns (html_str, code_blocks_list)."""
    t = palette(theme_key)
    is_dark = theme_key == 'night'
    code_blocks = []

    fence_re = re.compile(r'```([A-Za-z0-9_+#.-]*)\r?\n(.*?)```', re.DOTALL)
    placeholders = {}

    def _stash_fence(match):
        lang = (match.group(1) or '').strip()
        code = match.group(2)
        if code.endswith('\n'):
            code = code[:-1]
        idx = len(code_blocks)
        code_blocks.append(code)
        try:
            lexer = get_lexer_by_name(lang) if lang else TextLexer()
        except Exception:
            lexer = TextLexer()
        style_name = 'monokai' if is_dark else 'default'
        formatter = HtmlFormatter(nowrap=True, noclasses=True, style=style_name)
        highlighted = highlight(code, lexer, formatter)
        bg = '#171a22' if is_dark else '#f6f6f3'
        hdr_bg = '#1e222d' if is_dark else '#efefec'
        border = t['line']
        lang_label = html.escape(lang or 'code')
        key = f'CHENGYANCODEBLOCK{idx}END'
        placeholders[key] = (
            f'<table width="100%" border="0" cellspacing="0" cellpadding="0" '
            f'style="margin:10px 0;border:1px solid {border};background:{bg};">'
            f'<tr>'
            f'<td colspan="2" bgcolor="{hdr_bg}" style="padding:6px 12px;border:0;border-bottom:1px solid {border};">'
            f'<table width="100%" border="0" cellspacing="0" cellpadding="0" style="margin:0;border:0;background:transparent;"><tr>'
            f'<td bgcolor="{hdr_bg}" style="border:0;padding:0;font-size:11px;font-weight:600;color:{t["muted"]};font-family:\'Cascadia Mono\',Consolas,monospace;">{lang_label}</td>'
            f'<td bgcolor="{hdr_bg}" align="right" style="border:0;padding:0;font-size:11.5px;font-weight:500;">'
            f'<a href="codecopy:{idx}" style="color:{t["text2"]};text-decoration:none;">复制代码</a></td>'
            f'</tr></table></td></tr>'
            f'<tr><td colspan="2" bgcolor="{bg}" style="padding:12px 14px;border:0;">'
            f'<pre style="margin:0;white-space:pre-wrap;font-family:\'Cascadia Mono\',Consolas,monospace;font-size:13px;line-height:1.55;">'
            f'{highlighted}</pre></td></tr></table>'
        )
        return f'\n\n{key}\n\n'

    processed = fence_re.sub(_stash_fence, text or '')

    def _stash_math_block(match):
        key = f'CHENGYANMATH{len(placeholders)}END'
        rendered = _prettify_latex(match.group(1))
        placeholders[key] = (
            f'<div style="margin:8px 0;padding:8px 14px;background:{t["soft"]};'
            f'border-radius:8px;font-family:\'Cambria Math\',\'Times New Roman\',serif;font-size:15px;">{rendered}</div>'
        )
        return f'\n\n{key}\n\n'

    def _stash_math_inline(match):
        key = f'CHENGYANIMATH{len(placeholders)}END'
        rendered = _prettify_latex(match.group(1))
        placeholders[key] = (
            f'<span style="font-family:\'Cambria Math\',\'Times New Roman\',serif;font-size:15px;">{rendered}</span>'
        )
        return key

    processed = re.sub(r'\$\$(.+?)\$\$', _stash_math_block, processed, flags=re.DOTALL)
    processed = re.sub(r'\\\[(.+?)\\\]', _stash_math_block, processed, flags=re.DOTALL)
    processed = re.sub(r'(?<!\$)\$([^\$\n]{1,120}?)\$(?!\$)', _stash_math_inline, processed)
    processed = re.sub(r'\\\((.+?)\\\)', _stash_math_inline, processed)

    body = markdown.markdown(processed, extensions=['tables', 'nl2br', 'sane_lists'])
    body = body.replace('<table>', '<table width="100%" cellspacing="0" cellpadding="0">')
    for key, snippet in placeholders.items():
        body = body.replace(f'<p>{key}</p>', snippet).replace(key, snippet)

    css = f'''
    <style>
    body {{
        color:{t['text']};
        font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI";
        font-size:15px;
        line-height:1.7;
        margin:0;
    }}
    p {{ margin:0 0 10px 0; }}
    ul, ol {{ margin:6px 0 10px 0; padding-left:22px; }}
    li {{ margin:3px 0; }}
    code {{
        background:{t['soft']};
        padding:2px 6px;
        border-radius:5px;
        font-family:'Cascadia Mono',Consolas,monospace;
        font-size:13px;
    }}
    blockquote {{
        margin:8px 0;
        padding:8px 14px;
        border-left:2px solid {t['muted']};
        color:{t['text2']};
        background:{t['soft']};
    }}
    table {{ border-collapse:collapse; margin:10px 0; width:100%; }}
    th, td {{
        border:0;
        border-bottom:1px solid {t['line_subtle']};
        padding:9px 12px;
        text-align:left;
    }}
    th {{
        background:{t['soft']};
        color:{t['muted']};
        font-weight:600;
        font-size:12px;
    }}
    a {{ color:{t['accent']}; text-decoration:none; font-weight:500; }}
    h1, h2, h3, h4 {{ margin:14px 0 6px 0; font-weight:600; color:{t['text']}; }}
    h1 {{ font-size:18px; }} h2 {{ font-size:16.5px; }} h3 {{ font-size:15px; }}
    hr {{ border:0; border-top:1px solid {t['line']}; margin:14px 0; }}
    </style>
    '''
    return css + body, code_blocks
