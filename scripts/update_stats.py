"""Update README and contribution chart using GitHub's actual API data."""
import base64
import collections
import datetime as dt
import html
import hashlib
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
START = '<!-- GITHUB-DATA:START -->'
END = '<!-- GITHUB-DATA:END -->'


def request(path, body=None):
    token = os.environ.get('GH_TOKEN')
    if not token:
        raise RuntimeError('GH_TOKEN is required. Use the GitHub Actions workflow or set a token locally.')
    req = urllib.request.Request(
        'https://api.github.com' + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization': 'Bearer ' + token, 'User-Agent': 'iambao-profile',
                 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            retry_after = exc.headers.get('Retry-After')
            remaining = exc.headers.get('X-RateLimit-Remaining')
            retryable = exc.code in (429, 500, 502, 503, 504) or (
                exc.code == 403 and (retry_after is not None or remaining == '0'))
            if not retryable or attempt == 3:
                raise RuntimeError(f'GitHub API HTTP {exc.code}: {path}') from exc
            delay = 2 ** (attempt + 1)
            if retry_after and retry_after.isdigit():
                delay = max(delay, int(retry_after))
            elif remaining == '0' and exc.headers.get('X-RateLimit-Reset', '').isdigit():
                delay = max(delay, int(exc.headers['X-RateLimit-Reset']) - time.time() + 1)
            elif exc.code in (403, 429):
                delay = max(delay, 60)
            if delay > 60:
                raise RuntimeError('GitHub rate limit exceeded; existing data retained.') from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            if attempt == 3:
                raise RuntimeError(f'GitHub API request failed: {path}') from exc
            delay = 2 ** (attempt + 1)
        time.sleep(delay)


def collect(username):
    name = urllib.parse.quote(username, safe='')
    user = request('/users/' + name)
    repos, page = [], 1
    while True:
        batch = request(f'/users/{name}/repos?type=owner&per_page=100&page={page}')
        if not isinstance(batch, list):
            raise RuntimeError('Unexpected repository API response')
        repos.extend(r for r in batch if not r['private'] and r['owner']['login'].casefold() == username.casefold())
        if len(batch) < 100:
            break
        page += 1
    repos.sort(key=lambda r: r['full_name'].casefold())
    languages = collections.Counter()
    for repo in repos:
        if not repo['fork']:
            full = urllib.parse.quote(repo['full_name'], safe='/')
            data = request('/repos/' + full + '/languages')
            if not isinstance(data, dict) or any(not isinstance(n, int) or n < 0 for n in data.values()):
                raise RuntimeError('Invalid language data')
            languages.update(data)
    query = ('query($login:String!){user(login:$login){contributionsCollection{'
             'contributionCalendar{totalContributions weeks{contributionDays{date weekday contributionCount}}}}}}')
    result = request('/graphql', {'query': query, 'variables': {'login': username}})
    if result.get('errors') or not (result.get('data') or {}).get('user'):
        raise RuntimeError('GitHub GraphQL returned errors or no user; existing data retained.')
    calendar = result['data']['user']['contributionsCollection']['contributionCalendar']
    return user, repos, languages, calendar


def calendar_days(calendar):
    days = [d for w in calendar['weeks'] for d in w['contributionDays']]
    dates = [dt.date.fromisoformat(d['date']) for d in days]
    if not days or len(set(dates)) != len(dates) or dates != sorted(dates):
        raise ValueError('Invalid contribution calendar dates')
    if any(d['contributionCount'] < 0 or d['weekday'] != (date.weekday()+1) % 7 for d,date in zip(days,dates)):
        raise ValueError('Invalid contribution calendar day')
    if sum(d['contributionCount'] for d in days) != calendar['totalContributions']:
        raise ValueError('Contribution total does not match calendar')
    return days


def cell_text(value):
    # Literal table content only; escape HTML, Markdown and table delimiters.
    value = ' '.join(str(value).split())
    value = html.escape(value, quote=False).replace('\\', '&#92;')
    for c in '|`*_[ ]~!':
        if c != ' ':
            value = value.replace(c, f'&#{ord(c)};')
    return value or '—'


def language_rows(languages):
    return sorted(((lang,n) for lang,n in languages.items() if n > 0), key=lambda x: (-x[1],x[0].casefold(),x[0]))


def observed_languages(path, languages):
    previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    if not isinstance(previous, list) or any(not isinstance(x,str) or not x for x in previous):
        raise ValueError('Invalid language history')
    return sorted(set(previous) | {lang for lang,n in language_rows(languages)}, key=lambda x: (x.casefold(),x))


WIDTH = 900
PINK = '#ff67b3'
TEXT = '#ffe1f1'
MUTED = '#ca9ab8'


def escape(value):
    return html.escape(str(value), quote=True)


def card(height, title, subtitle, body, desc=''):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{height}" viewBox="0 0 900 {height}" role="img">',
             f'<title>{escape(title)}</title><desc>{escape(desc or subtitle)}</desc>',
             '<defs><linearGradient id="panel" x2="1" y2="1"><stop stop-color="#191021"/><stop offset="1" stop-color="#100d18"/></linearGradient><linearGradient id="bar"><stop stop-color="#ad367f"/><stop offset=".65" stop-color="#ff4da6"/><stop offset="1" stop-color="#ff9dd0"/></linearGradient></defs>',
             '<style>.pulse{animation:pulse 3.6s ease-in-out infinite}.edge{animation:edge 5s linear infinite}.fill{transform-box:fill-box;transform-origin:left;animation:load 1.4s ease-out both}.shine{animation:shine 4s linear infinite}@keyframes pulse{50%{opacity:.4}}@keyframes edge{to{stroke-dashoffset:-180}}@keyframes load{from{transform:scaleX(0)}to{transform:scaleX(1)}}@keyframes shine{from{transform:translateX(-150px)}to{transform:translateX(850px)}}@media(prefers-reduced-motion:reduce){.pulse,.edge,.fill,.shine{animation:none}.shine{display:none}}</style>',
             f'<rect x="1" y="1" width="898" height="{height-2}" rx="15" fill="url(#panel)" stroke="#783654"/>',
             f'<rect class="edge" x="3" y="3" width="894" height="{height-6}" rx="13" fill="none" stroke="#ff67b3" stroke-opacity=".75" stroke-dasharray="52 128"/>',
             '<path d="M16 36V16H40M860 16H884V36" fill="none" stroke="#ff67b3" stroke-width="2"/>',
             '<g font-family="monospace" fill="#ffe1f1">',
             '<circle class="pulse" cx="29" cy="32" r="4" fill="#ff67b3"/>',
             f'<text x="44" y="39" font-size="22" font-weight="bold" fill="#ff87c6">{escape(title)}</text>',
             f'<text x="870" y="38" text-anchor="end" font-size="13" fill="{MUTED}">{escape(subtitle)}</text>',
             '<path d="M24 56H876" stroke="#61304e"/>', body, '</g></svg>']
    result = ''.join(parts)
    ET.fromstring(result)
    return result


def render_activity(user, repos, calendar):
    owned = [r for r in repos if not r['fork'] and not r.get('private', False)]
    metrics = [
        ('PUBLIC REPOS', user['public_repos']),
        ('FOLLOWERS', user['followers']),
        ('REPO STARS', sum(r['stargazers_count'] for r in owned)),
        ('CONTRIBUTIONS', calendar['totalContributions']),
    ]
    body = []
    layout = [(25, 72), (455, 72), (25, 182), (455, 182)]
    for (label, n), (x, y) in zip(metrics, layout):
        width, height = 420, 92
        size = min(40, 520 // max(1, len(f'{n:,}')))
        body.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="10" fill="#251329" stroke="#59314e"/>'
            f'<path d="M{x+12} {y+13}h26" stroke="#ff67b3" stroke-width="2"/>'
            f'<text x="{x+width/2}" y="{y+31}" text-anchor="middle" font-size="17" fill="{MUTED}">{label}</text>'
            f'<text x="{x+width/2}" y="{y+69}" text-anchor="middle" font-size="{size}" font-weight="bold" fill="{PINK}">{n:,}</text>'
        )
    return card(292, '01 // GITHUB ACTIVITY', 'GITHUB API', ''.join(body), ', '.join(f'{label}: {n}' for label,n in metrics))


# Devicon logos: local copies first, then the pinned catalog checked out in CI.
# Explicit aliases avoid confusing languages with unrelated projects or frameworks.
LOGOS = {
    'Python':'python', 'JavaScript':'javascript', 'TypeScript':'typescript',
    'Java':'java', 'C':'c', 'C++':'cplusplus', 'C#':'csharp', 'HTML':'html5',
    'CSS':'css3', 'Go':'go', 'Rust':'rust', 'PHP':'php', 'Ruby':'ruby',
    'Kotlin':'kotlin', 'Swift':'swift', 'PowerShell':'powershell', 'Dart':'dart',
    'R':'r', 'Julia':'julia', 'Lua':'lua', 'Perl':'perl', 'Scala':'scala',
    'Haskell':'haskell', 'Elixir':'elixir', 'Erlang':'erlang', 'Clojure':'clojure',
    'F#':'fsharp', 'OCaml':'ocaml', 'Objective-C':'objectivec', 'Groovy':'groovy',
    'Visual Basic .NET':'visualbasic', 'MATLAB':'matlab', 'Fortran':'fortran',
    'Zig':'zig', 'Nim':'nim', 'Crystal':'crystal', 'Solidity':'solidity',
    'V':'vlang', 'Svelte':'svelte', 'Vue':'vuejs', 'Sass':'sass', 'Less':'less',
    'SCSS':'sass', 'Markdown':'markdown', 'LaTeX':'latex', 'TeX':'latex',
    'JSON':'json', 'YAML':'yaml', 'XML':'xml', 'TOML':'toml', 'Dockerfile':'docker',
    'CMake':'cmake', 'D':'d', 'Bash':'bash',
}
# SQL and Shell are intentionally not mapped to a particular database or shell.


def logo_data(lang):
    slug = LOGOS.get(lang)
    if not slug:
        return None
    local = ROOT/'assets'/'icons'/f'{slug}.svg'
    catalog = ROOT/'.devicon'/'icons'/slug
    for path in (local, catalog/f'{slug}-original.svg', catalog/f'{slug}-plain.svg'):
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
            if len(raw) > 200_000:
                continue
            root = ET.fromstring(raw)
            if root.tag != '{http://www.w3.org/2000/svg}svg':
                continue
            # No scripts, foreign objects or external references in embedded icons.
            if any(node.tag.rsplit('}',1)[-1] in ('script','foreignObject','image')
                   or any(k.lower().startswith('on') or (k.rsplit('}',1)[-1]=='href' and not v.startswith('#'))
                          or re.search(r'url\(\s*[\"\']?(?!#)[^#\s\"\']', v)
                          for k,v in node.attrib.items()) for node in root.iter()):
                continue
            return base64.b64encode(raw).decode('ascii')
        except (OSError, ET.ParseError):
            continue
    return None


def icon(lang, x, y):
    data = logo_data(lang)
    tile = f'<rect x="{x}" y="{y}" width="40" height="31" rx="6" fill="#f2e9f2" stroke="#ffd2e9" stroke-opacity=".35"/>'
    if data:
        return tile + (f'<image x="{x+7}" y="{y+2}" width="26" height="26" '
                       f'href="data:image/svg+xml;base64,{data}" preserveAspectRatio="xMidYMid meet"/>')
    # An honest generic symbol, not a fabricated or mismatched language logo.
    return (f'<rect x="{x}" y="{y}" width="40" height="31" rx="6" fill="#39223e" stroke="#ca9ab8" stroke-opacity=".45"/>'
            f'<path d="M{x+13} {y+10}l-5 5 5 5m14-10 5 5-5 5m-4-13-6 16" '
            'stroke="#ffe1f1" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')


def fit_label(label, max_chars=36):
    return escape(label if len(label)<=max_chars else label[:max_chars-1]+'…')


def render_languages(languages, history=None):
    current = language_rows(languages)
    total = sum(n for _, n in current)
    history = sorted(set(history if history is not None else [lang for lang,_ in current]) | {lang for lang,_ in current}, key=lambda x:(x.casefold(),x))
    body = []
    y = 76
    for i, (lang,n) in enumerate(current):
        share = 100*n/total
        bar_width = 850*n/total
        body.extend([icon(lang,25,y), f'<text x="78" y="{y+22}" font-size="22"><title>{escape(lang)}</title>{fit_label(lang)}</text>',
                     f'<text x="875" y="{y+22}" text-anchor="end" font-size="21" fill="{PINK}">{share:.1f}%</text>',
                     f'<rect x="25" y="{y+40}" width="850" height="10" rx="5" fill="#39223e"/>',
                     f'<rect class="fill" x="25" y="{y+40}" width="{bar_width:.5f}" height="10" rx="5" fill="url(#bar)"/>',
                     f'<clipPath id="bar{i}"><rect x="25" y="{y+40}" width="{bar_width:.5f}" height="10" rx="5"/></clipPath>',
                     f'<g clip-path="url(#bar{i})"><rect class="shine" x="25" y="{y+40}" width="65" height="10" rx="5" fill="#fff0fa" opacity=".4"/></g>'])
        y += 72
    if not current:
        body.append(f'<text x="25" y="{y+20}" font-size="20" fill="{MUTED}">No current language data reported.</text>')
        y += 48
    desc = '; '.join(f'{lang}: {100*n/total:.1f}%' for lang,n in current) if total else 'No current language data.'
    if history and not total:
        desc += '; observed history: ' + ', '.join(history)
    return card(max(182, y + 24),'02 // LANGUAGE SIGNAL','GITHUB LINGUIST', ''.join(body), desc)


def render_calendar(calendar):
    days = calendar_days(calendar)
    weeks = calendar['weeks']
    step = min(15.5, 840 / max(1,len(weeks)))
    cell = max(1, min(12,step-2))
    colors = ['#31203a', '#70315b', '#ad3c79', '#ee4f9f', '#ffb6db']
    first,last = days[0]['date'],days[-1]['date']
    count = calendar['totalContributions']
    body = [f'<text x="25" y="87" font-size="23" font-weight="bold" fill="{TEXT}">{count:,} contributions</text>',
            f'<text x="875" y="86" text-anchor="end" font-size="14" fill="{MUTED}">{first} — {last} / {len(days)} days</text>']
    last_label_x = -100
    for i,w in enumerate(weeks):
        for d in w['contributionDays']:
            date = dt.date.fromisoformat(d['date'])
            n = d['contributionCount']
            level = 0 if not n else 1 if n <= 2 else 2 if n <= 5 else 3 if n <= 10 else 4
            x,y = 30 + i*step, 122+d['weekday']*15.5
            if date.day == 1 and x-last_label_x >= 42 and x < 847:
                body.append(f'<text x="{x:.2f}" y="112" font-size="13" fill="{MUTED}">{date.strftime("%b")}</text>')
                last_label_x = x
            body.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{cell:.2f}" height="12" rx="2" fill="{colors[level]}"><title>{d["date"]}: {n}</title></rect>')
            if n:
                body.append(f'<rect class="pulse" x="{x:.2f}" y="{y:.2f}" width="{cell:.2f}" height="12" rx="2" fill="none" stroke="#ffb6db" stroke-opacity=".65"/>')
    body.extend([f'<text x="25" y="259" font-size="14" fill="{MUTED}">Daily contributions / GitHub visibility rules</text>', '<text x="675" y="259" font-size="13">0</text>'])
    for i,c in enumerate(colors):
        body.append(f'<rect x="{698+i*28}" y="247" width="16" height="16" rx="3" fill="{c}"/>')
    body.append('<text x="838" y="259" font-size="13">11+</text>')
    return card(280,'03 // CONTRIBUTION SIGNAL','GITHUB CALENDAR',''.join(body),f'{count} contributions over {len(days)} days from {first} to {last}.')


def generated_path(name, svg):
    digest = hashlib.sha256(svg.encode('utf-8')).hexdigest()[:24]
    return f'assets/generated/{name}-{digest}.svg'


def render_cards(user, repos, languages, calendar, history=None):
    return {'activity': render_activity(user, repos, calendar),
            'languages': render_languages(languages, history),
            'contributions': render_calendar(calendar)}


def render_markdown(user, repos, languages, calendar, history=None, cards=None):
    if cards is None:
        cards = render_cards(user, repos, languages, calendar, history)
    paths = {name: generated_path(name, svg) for name, svg in cards.items()}
    days = calendar_days(calendar)
    current = language_rows(languages)
    total = sum(n for _,n in current)
    history = history if history is not None else [lang for lang,_ in current]
    summary = ', '.join(f'{lang} {100*n/total:.1f}%' for lang,n in current) if total else 'No current language data'
    alt_lang = escape(summary)
    stars = sum(r['stargazers_count'] for r in repos if not r['fork'] and not r.get('private',False))
    alt_activity = f'GitHub activity: {user["public_repos"]} public repos, {user["followers"]} followers, {stars} public non-fork repo stars, {calendar["totalContributions"]} contributions'
    alt_calendar = f'{calendar["totalContributions"]} contributions across {len(days)} calendar days, {days[0]["date"]} to {days[-1]["date"]}'
    return ('<div align="center">\n'
            f'  <img src="{paths["activity"]}" width="100%" alt="{alt_activity}" />\n'
            f'  <img src="{paths["languages"]}" width="100%" alt="{alt_lang}" />\n'
            f'  <img src="{paths["contributions"]}" width="100%" alt="{alt_calendar}" />\n'
            '</div>\n')


def replace_section(readme, markdown, now=None, force_timestamp=False):
    if readme.count(START) != 1 or readme.count(END) != 1:
        raise ValueError('README data markers missing or duplicated')
    head,rest = readme.split(START)
    old,tail = rest.split(END)
    old_body = re.sub(r'\n\n_Last data change: [^\n]+_\s*$', '', old.strip()).strip()
    if old_body == markdown.strip() and not force_timestamp:
        return readme
    now = now or dt.datetime.now(dt.timezone.utc)
    stamp = now.strftime('%Y-%m-%d %H:%M UTC')
    return head+START+'\n\n'+markdown.rstrip()+f'\n\n_Last data change: {stamp}_\n\n'+END+tail


def write_if_changed(path, content):
    data = content.encode('utf-8')
    if path.exists() and path.read_bytes() == data:
        return False
    temp = path.with_name(path.name+'.tmp')
    temp.write_bytes(data)
    temp.replace(path)
    return True


def update(user, repos, languages, calendar, root=ROOT):
    root = Path(root)
    readme = root/'README.md'
    history_path = root/'data'/'language-history.json'
    history = observed_languages(history_path, languages)
    history_json = json.dumps(history, ensure_ascii=False, indent=2)+'\n'
    cards = render_cards(user, repos, languages, calendar, history)
    markdown = render_markdown(user, repos, languages, calendar, history, cards)
    outputs = {root/generated_path(name, svg): svg for name, svg in cards.items()}
    outputs[history_path] = history_json
    changed = any(not p.exists() or p.read_bytes()!=v.encode('utf-8') for p,v in outputs.items())
    updated = replace_section(readme.read_text(encoding='utf-8'), markdown, force_timestamp=changed)
    # Validate everything before touching the working tree.
    for path,content in outputs.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        write_if_changed(path,content)
    write_if_changed(readme,updated)
    # Only remove superseded files owned by this generator.
    for path in (root/'assets'/'generated').glob('*.svg'):
        if re.fullmatch(r'(activity|languages|contributions)-[0-9a-f]{24}\.svg', path.name) and path not in outputs:
            path.unlink()


def main():
    username = os.environ.get('PROFILE_USER','ngogiabao-310305')
    update(*collect(username))


if __name__ == '__main__':
    main()
