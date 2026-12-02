"""Zero-clutter hybrid router: keeps concept lookups local and escalates hard/calc queries to cloud."""
import re

from .secrets import get_cloud_api_key

_CALC_PATTERNS = (
    # Explicit math / equations / operators (require digits or math symbols so prose notation like h = H(x) stays local)
    re.compile(r'(?:\d\s*[+\-*/^×÷=]\s*\d|\d+\s*[a-z]\s*[+\-*/=]|\b[a-z]\s*=\s*-?\d|[∑∏∫√≈≠≤≥]|(?:\bdet|\bmatrix|\bmod|\bgcd|\blcm|\blog|\bsin|\bcos|\btan|\blim)\b)', re.I),
    # Base conversion / IPv6 / subnet / hex / binary
    re.compile(r'\b(?:0x[0-9a-f]+|0b[01]+|[01]{8,}|(?:[0-9a-f]{1,4}:){2,}[0-9a-f]{0,4}|/\d{1,3})\b', re.I),
    # Code / complexity / crypto / math Chinese & bounded English action triggers
    re.compile(
        r'(?:计算|求解|推导|证明|化简|方程|不等式|行列式|矩阵|特征值|逆矩阵|微积分|导数|积分|极限|'
        r'概率|方差|期望|标准差|分布|假设检验|回归|进制|十六进制|二进制|八进制|补码|反码|'
        r'子网掩码|掩码|网络号|广播地址|伴随式|生成矩阵|校验矩阵|海明码|'
        r'加密|解密|密文|明文|换位密码|凯撒|仿射|RSA|AES|模逆|逆元|欧几里得|'
        r'时间复杂度|空间复杂度|递归|动态规划|代码报错|为什么报错)|'
        r'\b(?:calculate|calculation|calculations|compute|solve|derive|prove|simplify|convert|expand|'
        r'determinant|eigenvalue|plaintext|ciphertext|modular|inverse|syndrome|parity|'
        r'subnet|cidr|ipv6|hexadecimal|hex|binary|complexity|debug|trace)\b|'
        r'\b(?:encrypt|decrypt)\s+(?:the\s+)?(?:plaintext|ciphertext|message\s+["\']|["\'])|'
        r'\b(?:caesar|transposition|vigenere|affine|playfair|rail\s+fence)\s+cipher\b',
        re.I,
    ),
)

_GREETING_RE = re.compile(
    r'^(?:你好|您好|hi|hello|hey|在吗|测试|test|谢谢|感谢|thanks|thank you|ok|好的|嗯|早|晚安)[!！。.~～?？\s]*$',
    re.I,
)


def parse_route_prefix(question):
    """Parse invisible single-line prefix overrides ('! ...' -> cloud, '@ ...' -> local)."""
    raw = question or ''
    stripped = raw.lstrip()
    for prefix, target in (('! ', 'cloud'), ('！', 'cloud'), ('/cloud ', 'cloud'), ('@ ', 'local'), ('＠', 'local'), ('/local ', 'local')):
        if stripped.lower().startswith(prefix):
            return target, stripped[len(prefix):].strip()
    return None, raw


def is_trivial_greeting(text):
    cleaned = (text or '').strip()
    if not cleaned:
        return True
    if len(cleaned) <= 2 and not re.search(r'[0-9=+\-*/]', cleaned):
        return True
    return bool(_GREETING_RE.match(cleaned))


def is_calculation_or_hard_query(question, ocr_text=''):
    combined = f"{question or ''}\n{ocr_text or ''}".strip()
    if not combined:
        return False, ''
    for pat in _CALC_PATTERNS:
        if pat.search(combined):
            return True, 'calc'
    return False, ''


def decide_route(
    settings,
    question,
    ocr_text='',
    preloaded_hits=(),
    has_local_docs=False,
    force_route=None,
    has_image=False,
    api_key=None,
):
    provider = settings.get('cloud_provider', 'deepseek')
    key = (api_key if api_key is not None else get_cloud_api_key(provider)).strip()
    cloud_ready = bool(settings.get('cloud_enabled', False) and key)
    include_kb = bool(settings.get('cloud_include_kb', True))

    if force_route == 'local':
        return {'target': 'local', 'reason': 'manual_local', 'include_kb': True}
    if settings.get('strict_sources', False):
        return {'target': 'local', 'reason': 'strict_sources', 'include_kb': True}
    if not cloud_ready:
        return {'target': 'local', 'reason': 'cloud_unconfigured', 'include_kb': True}
    if force_route == 'cloud':
        return {'target': 'cloud', 'reason': 'manual_cloud', 'include_kb': include_kb}

    is_calc, _ = is_calculation_or_hard_query(question, ocr_text)
    if is_calc and settings.get('cloud_route_calc', True):
        return {'target': 'cloud', 'reason': 'calc_or_reasoning', 'include_kb': include_kb}

    combined = f"{question or ''} {ocr_text or ''}".strip()
    if settings.get('cloud_route_miss', True) and not preloaded_hits:
        if has_image or (len(combined) >= 4 and not is_trivial_greeting(combined)):
            return {'target': 'cloud', 'reason': 'kb_miss', 'include_kb': include_kb}

    return {'target': 'local', 'reason': 'kb_hit_local', 'include_kb': True}
