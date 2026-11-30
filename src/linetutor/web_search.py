"""Clean, zero-API-key web search fallback (Bing RSS + Wikipedia MediaWiki API)."""
import html
import re
import xml.etree.ElementTree as ET
import requests
from .transport import checked

HEADERS = {
    'User-Agent': 'Chengyan/0.4 (Local Desktop Assistant)',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}


def _strip_tags(text):
    text = re.sub(r'<[^>]+>', '', text or '')
    return re.sub(r'\s+', ' ', html.unescape(text)).strip()


def _bing_rss(query, max_results=5, news=False, timeout=7):
    url = 'https://www.bing.com/news/search' if news else 'https://www.bing.com/search'
    resp = requests.get(url, params={'q': query, 'format': 'rss'}, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    if '<item>' not in resp.text:
        return []
    root = ET.fromstring(resp.text)
    results = []
    for item in root.findall('.//item'):
        title = _strip_tags(item.findtext('title'))
        link = (item.findtext('link') or '').strip()
        desc = _strip_tags(item.findtext('description'))
        if not title or not link:
            continue
        results.append({'title': title, 'url': link, 'snippet': desc[:400], 'source': 'Bing News' if news else 'Bing'})
        if len(results) >= max_results:
            break
    return results


def _wiki_search(query, max_results=3, timeout=6):
    has_cjk = bool(re.search(r'[\u4e00-\u9fff]', query))
    lang = 'zh' if has_cjk else 'en'
    url = f'https://{lang}.wikipedia.org/w/api.php'
    resp = requests.get(
        url,
        params={'action': 'query', 'list': 'search', 'srsearch': query, 'format': 'json', 'srlimit': max_results},
        headers=HEADERS,
        timeout=timeout,
    )
    resp.raise_for_status()
    items = resp.json().get('query', {}).get('search', [])
    results = []
    for it in items:
        title = it.get('title', '').strip()
        snippet = _strip_tags(it.get('snippet', ''))
        if not title:
            continue
        results.append({
            'title': title + ' - Wikipedia',
            'url': f'https://{lang}.wikipedia.org/wiki/{requests.utils.quote(title.replace(" ", "_"))}',
            'snippet': snippet[:400],
            'source': 'Wikipedia',
        })
    return results


def search_web(query, max_results=5, cancel=None):
    """Search the web cleanly using documented RSS/JSON endpoints.
    Returns (results_list, warning_str)."""
    checked(cancel)
    query = (query or '').strip()
    if not query:
        return [], ''
    max_results = max(1, min(8, int(max_results)))
    results = []
    seen_urls = set()
    errors = []

    def add_items(items):
        for it in items:
            u = it.get('url', '')
            if u and u not in seen_urls:
                seen_urls.add(u)
                results.append(it)
            if len(results) >= max_results:
                return

    # 1. Primary: Bing RSS general web search
    try:
        add_items(_bing_rss(query, max_results=max_results, news=False))
    except Exception as exc:
        errors.append(f'Bing: {type(exc).__name__}')
    checked(cancel)

    # 2. If query asks about recent news/events or general search returned few hits, supplement with Bing News
    news_hint = any(k in query.lower() for k in ('最新', '新闻', '今天', '2026', '发布', 'latest', 'news', 'release'))
    if len(results) < max_results and (news_hint or len(results) < 2):
        try:
            add_items(_bing_rss(query, max_results=max_results - len(results), news=True))
        except Exception as exc:
            errors.append(f'News: {type(exc).__name__}')
    checked(cancel)

    # 3. Fallback: Wikipedia MediaWiki API if still sparse
    if len(results) < 2:
        try:
            add_items(_wiki_search(query, max_results=max_results - len(results)))
        except Exception as exc:
            errors.append(f'Wiki: {type(exc).__name__}')

    warning = ''
    if not results and errors:
        warning = '联网检索暂不可用（' + '; '.join(errors) + '）'
    return results[:max_results], warning
