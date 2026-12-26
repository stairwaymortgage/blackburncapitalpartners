#!/usr/bin/env python3
"""Adds missing search markup (JSON-LD) to every built page of this site.

It only ADDS. A page that already has a kind of markup keeps it untouched:
  - page info (WebPage)          when the page has no page-level type
  - breadcrumbs                  on inner pages that have none
  - business info (Organization) on the home page when there is none
  - FAQPage                      only where the page visibly shows questions with answers
Nothing visible on any page changes. Standard library only. Never fails the build.

Usage: python3 scripts/schema_fill.py [dir ...]   (settings: schema.config.json beside this file)
"""
import html as H
import json
import os
import re
import sys
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
MARK = 'data-schema-fill'
SKIP_DIRS = {'node_modules', '.git', '.github', 'components', 'partials', 'includes', '_includes', '_src', '_source',
             '_generator', '_build', 'templates', '_templates', 'scripts', 'emails', 'email-templates', 'supabase', 'docs',
             '.vercel', 'api', '_archive', 'archive', 'drafts'}
PAGE_TYPES = {'WebPage', 'Article', 'BlogPosting', 'NewsArticle', 'TechArticle', 'FAQPage', 'QAPage', 'CollectionPage',
              'AboutPage', 'ContactPage', 'ItemPage', 'ProfilePage', 'RealEstateListing', 'SearchResultsPage',
              'CheckoutPage', 'MedicalWebPage', 'LearningResource'}
BIZ_TYPES = {'Organization', 'LocalBusiness', 'FinancialService', 'RealEstateAgent', 'MortgageBroker', 'Corporation',
             'NGO', 'ProfessionalService', 'GovernmentOffice', 'GovernmentOrganization', 'MusicGroup',
             'HomeAndConstructionBusiness', 'GeneralContractor', 'LodgingBusiness', 'VacationRental', 'TravelAgency',
             'InsuranceAgency', 'Person', 'NewsMediaOrganization', 'EducationalOrganization', 'RecordLabel'}
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}
HIDE = {'script', 'style', 'noscript', 'template', 'svg', 'nav', 'header', 'footer', 'form', 'select', 'button_in_form'}
CTA = re.compile(r"^(before (you|we)|which one (fits|is right)|how can we help|who should you|need |real estate investor|ready|still|have (a |more |any )?questions?|got (a )?questions?|questions\b|want|looking|need (help|a |to talk)|"
                 r"thinking (of|about)|interested|wondering|not sure|curious|prefer|sound|who wants|why wait|like what|see what)", re.I)
LD = re.compile(r'<script\b[^>]*type\s*=\s*["\']?application/ld\+json["\']?[^>]*>(.*?)</script>', re.S | re.I)


class Node:
    __slots__ = ('tag', 'attrs', 'kids', 'parent')

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.kids, self.parent = tag, attrs, [], parent


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node('#root', {}, None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        if tag == 'p' and self.cur.tag == 'p':
            self.cur = self.cur.parent
        if tag == 'li' and self.cur.tag == 'li':
            self.cur = self.cur.parent
        n = Node(tag, {k: (v or '') for k, v in attrs}, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(Node(tag, {k: (v or '') for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def text(n, skip=HIDE):
    if isinstance(n, str):
        return n
    if n.tag in skip:
        return ''
    out = ''.join(text(k, skip) for k in n.kids)
    if n.tag in ('p', 'li', 'div', 'br', 'tr', 'h2', 'h3', 'h4', 'h5', 'ul', 'ol', 'td', 'th', 'dd', 'dt'):
        out = ' ' + out + ' '
    return out


def clean(s):
    return re.sub(r'\s+', ' ', s).strip()


def walk(n):
    for k in n.kids:
        if isinstance(k, Node):
            yield k
            yield from walk(k)


def hidden_ctx(n):
    while n is not None:
        if n.tag in ('nav', 'header', 'footer', 'form', 'template', 'noscript', 'aside'):
            return True
        if 'hidden' in n.attrs or n.attrs.get('aria-hidden') == 'true' and n.tag != 'div':
            return True
        n = n.parent
    return False


def faq_ctx(n):
    while n is not None:
        if re.search(r'faq|accordion|q-and-a|\bqa\b', (n.attrs.get('class', '') + ' ' + n.attrs.get('id', '')), re.I):
            return True
        n = n.parent
    return False


def has_tag(n, tags):
    return isinstance(n, Node) and (n.tag in tags or any(has_tag(k, tags) for k in n.kids))


HEAD = ('h1', 'h2', 'h3', 'h4', 'h5', 'dt', 'summary')


def interactive(n):
    """Answer choices, quiz steps and clickable cards are not answers."""
    return isinstance(n, Node) and ('onclick' in n.attrs or bool(re.search(r'option|choice|quiz|answers-grid', n.attrs.get('class', ''), re.I))
                                    or any(interactive(k) for k in n.kids))


def not_qa_area(n):
    while n is not None:
        if n.tag in ('a', 'label', 'fieldset') or re.search(r'quiz|wizard|funnel|survey|diagnostic|\bstep[-_ ]|hero-cta|cta[-_]', n.attrs.get('class', '') + ' ' + n.attrs.get('id', ''), re.I):
            return True
        n = n.parent
    return False


def sentence(a):
    """A written answer: has a full sentence, is not a byline, a list of choices or a sales line."""
    if len(a) < 40 or '\u2192' in a or '\u203a' in a or not re.search(r'[.!](\s|$|")', a):
        return False
    if re.match(r'(\d+ min read|updated\b|by [A-Z]|disclosure\b|one tap\b|so we\b|get (a|your)\b|take \d+ seconds)', a, re.I):
        return False
    return a.count('?') < 3


def answer_after(q):
    """Visible text that follows a question, stopping at the next heading or question."""
    node, hops = q, 0
    while node.parent is not None and hops < 3:
        sibs = node.parent.kids
        i = next(i for i, k in enumerate(sibs) if k is node)
        parts = []
        for k in sibs[i + 1:]:
            if isinstance(k, str):
                parts.append(k)
                continue
            if k.tag in HEAD or has_tag(k, HEAD) or k.tag in ('form', 'footer', 'nav') or has_tag(k, ('form', 'input', 'summary', 'select', 'textarea')):
                break
            if (k.tag == 'a' and re.search(r'btn|button|cta', k.attrs.get('class', ''), re.I)) or has_tag(k, ('button',)):
                break
            if interactive(k):
                break
            parts.append(text(k))
        a = clean(' '.join(parts))
        if a:
            return a
        # accordion: the question sits in its own wrapper, the answer is the wrapper's next sibling
        if len([k for k in sibs if isinstance(k, Node) and k.tag not in ('span', 'i', 'svg')]) > 1:
            return ''
        node, hops = node.parent, hops + 1
    return ''


def faq_pairs(tree, h1):
    found, seen, strong = [], set(), False
    faq_heading = False
    for n in walk(tree.root):
        if n.tag == 'h2' and re.search(r'\bfaqs?\b|frequently asked|common questions|questions (people|we|buyers|sellers|owners)|your questions', text(n), re.I):
            faq_heading = True
        q = a = None
        ctx = False
        if n.tag == 'summary' and n.parent is not None and n.parent.tag == 'details':
            q = clean(text(n))
            a = clean(''.join(text(k) for k in n.parent.kids if k is not n))
            ctx = True
        elif n.tag in ('h2', 'h3', 'h4', 'h5', 'dt') or (n.tag == 'button' and faq_ctx(n)):
            q = clean(text(n))
            if not q.endswith('?'):
                continue
            a = answer_after(n)
            ctx = faq_ctx(n) or faq_heading
        else:
            continue
        q = re.sub(r'\s*[+\u2212\u25be\u25bc\u203a\u2304]+$', '', q).strip()
        if not q or not (q.endswith('?') or (ctx and faq_ctx(n))):
            continue
        if len(q) < 12 or len(q) > 250 or CTA.search(q) or hidden_ctx(n) or (n.tag != 'summary' and not_qa_area(n)):
            continue
        if not a or not sentence(a) or q in seen:
            continue
        seen.add(q)
        strong = strong or ctx
        found.append((q, a[:4000]))
    if found and (strong or len(found) >= 2):
        return found
    if h1 is not None:
        q = clean(text(h1))
        if q.endswith('?') and len(q) >= 15 and not CTA.search(q) and not hidden_ctx(h1) and not not_qa_area(h1):
            a = answer_after(h1)
            if len(a) >= 120 and sentence(a):
                return [(q, a[:4000])]
    return []


def types_of(raw):
    types, bad = set(), 0

    def rec(o):
        if isinstance(o, dict):
            t = o.get('@type')
            for x in (t if isinstance(t, list) else [t]):
                if isinstance(x, str):
                    types.add(x)
            # nested publisher/author organisations do not count as the page's own business markup
            for k, v in o.items():
                if k not in ('publisher', 'author', 'provider', 'worksFor', 'brand', 'seller'):
                    rec(v)
        elif isinstance(o, list):
            for v in o:
                rec(v)

    for m in LD.finditer(raw):
        try:
            rec(json.loads(m.group(1).strip()))
        except Exception:
            bad += 1
    return types, bad


def meta(tree, **want):
    for n in walk(tree.root):
        if n.tag == want['tag'] and n.attrs.get(want['key'], '').lower() == want['val']:
            return n.attrs.get(want['get'], '')
    return ''


def url_path(rel, cfg):
    p = '/' + rel.replace(os.sep, '/')
    if p.endswith('/index.html'):
        p = p[:-len('index.html')]
        if not cfg.get('trailingSlash') and p != '/':
            p = p.rstrip('/')
    elif p.endswith('.html') and cfg.get('cleanUrls', True):
        p = p[:-5] + ('/' if cfg.get('trailingSlash') else '')
    return p


def served_path(rel, cfg):
    """The address a file is served at, allowing for this site's vercel.json rewrites."""
    p = url_path(rel, cfg)
    return cfg.get('served', {}).get(norm_path(p), p)


def rewrite_map(start):
    """{file address: public address} from the nearest vercel.json."""
    out, d = {}, os.path.abspath(start)
    for _ in range(3):
        f = os.path.join(d, 'vercel.json')
        if os.path.isfile(f):
            try:
                v = json.load(open(f, encoding='utf-8'))
            except Exception:
                return out
            for r in (v.get('rewrites') or []):
                src, dst = r.get('source', ''), r.get('destination', '')
                if src and dst.startswith('/') and not re.search(r'[:*(]', src + dst) and not r.get('has'):
                    out.setdefault(norm_path(dst), src)
            return out
        d = os.path.dirname(d)
    return out


def norm_path(u):
    p = re.sub(r'^https?://[^/]+', '', u).split('?')[0].split('#')[0]
    p = re.sub(r'(index)?\.html$', '', p)
    return p.rstrip('/') or '/'


PRIVATE = re.compile(r'(^|/)(admin[^/]*|login[^/]*|dashboard[^/]*|inbox|saved)(/|\.html$)|SAVED_|DO_NOT')


def pages(root, cfg):
    skip = SKIP_DIRS - set(cfg.get('keepDirs', []))
    for d, ds, fs in os.walk(root):
        ds[:] = sorted(x for x in ds if x not in skip and x not in cfg.get('skipDirs', []))
        for f in sorted(fs):
            if f.endswith('.html') and not PRIVATE.search(os.path.relpath(os.path.join(d, f), root).replace(os.sep, '/')):
                yield os.path.join(d, f)


def sitemap_paths(roots):
    out = set()
    for root in roots:
        for d, ds, fs in os.walk(root):
            ds[:] = [x for x in ds if x not in ('node_modules', '.git')]
            for f in fs:
                if re.match(r'sitemap.*\.xml$', f):
                    try:
                        for u in re.findall(r'<loc>\s*([^<\s]+)\s*</loc>', open(os.path.join(d, f), encoding='utf-8', errors='ignore').read()):
                            if not u.endswith('.xml'):
                                out.add(norm_path(u))
                    except OSError:
                        pass
    return out


def build(raw, rel, cfg, names, dry):
    """Returns (new_html or None, info)."""
    info = {'skip': None, 'added': [], 'bad': 0, 'path': served_path(rel, cfg)}
    key = rel.replace(os.sep, '/')
    if key in cfg.get('skip', []):
        info['skip'] = 'private'
        return None, info
    if key in cfg.get('per_file', {}):
        cfg = dict(cfg, **cfg['per_file'][key])  # one file served on its own domain
    low = raw.lower()
    if '<head' not in low or '</' not in low:
        info['skip'] = 'fragment'
        return None, info
    if re.search(r'<meta[^>]+http-equiv\s*=\s*["\']refresh', raw, re.I):
        info['skip'] = 'redirect'
        return None, info
    if re.search(r'<meta[^>]+name\s*=\s*["\']robots["\'][^>]+noindex', raw, re.I) or re.search(r'<meta[^>]+noindex[^>]+name\s*=\s*["\']robots', raw, re.I):
        info['skip'] = 'noindex'
        return None, info
    if re.match(r'/(404|500)/?$', info['path']):
        info['skip'] = 'error page'
        return None, info
    types, info['bad'] = types_of(raw)
    if MARK in raw:
        info['skip'] = 'done before'
        return None, info
    tree = Tree()
    tree.feed(raw)
    base = cfg['url'].rstrip('/')
    canon = meta(tree, tag='link', key='rel', val='canonical', get='href')
    url = canon if canon.startswith(('http://', 'https://')) else base + info['path']
    home = info['path'] == '/' or norm_path(url) == '/'
    m_host = re.match(r'https?://[^/]+', url)
    if m_host:
        base = m_host.group(0)  # use the same host the page itself calls its own (www or not)
    h1 = next((n for n in walk(tree.root) if n.tag == 'h1'), None)
    title_node = next((n for n in walk(tree.root) if n.tag == 'title'), None)
    title = clean(text(title_node, skip=set())) if title_node is not None else ''
    head_text = clean(text(h1, skip={'script', 'style', 'svg'})) if h1 is not None else ''
    name = title or head_text or cfg['name']
    org = {'@type': 'Organization', 'name': cfg['name'], 'url': base + '/'}
    graph = []
    if not (types & PAGE_TYPES):
        node = {'@type': 'WebPage', 'url': url, 'name': name, 'publisher': org}
        desc = meta(tree, tag='meta', key='name', val='description', get='content')
        if desc:
            node['description'] = clean(desc)
        html_node = next((n for n in walk(tree.root) if n.tag == 'html'), None)
        if html_node is not None and html_node.attrs.get('lang'):
            node['inLanguage'] = html_node.attrs['lang']
        graph.append(node)
        info['added'].append('page')
    if not home and 'BreadcrumbList' not in types:
        crumbs = [('Home', base + '/')]
        parts = [p for p in norm_path(url).split('/') if p]
        for i in range(1, len(parts)):
            parent = '/' + '/'.join(parts[:i])
            if parent in names:
                crumbs.append((names[parent][0], base + re.sub(r'^https?://[^/]+', '', names[parent][1])))
        short = head_text if 0 < len(head_text) <= 90 else re.split(r'\s+[|\u2013\u2014\u00b7-]\s+', name)[0]
        crumbs.append((short, url))
        graph.append({'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': u} for i, (n, u) in enumerate(crumbs)]})
        info['added'].append('crumbs')
    if home and not (types & BIZ_TYPES):
        biz = {'@type': cfg.get('type', 'Organization'), 'name': cfg['name'], 'url': base + '/'}
        graph.append(biz)
        info['added'].append('business')
    if not (types & {'FAQPage', 'QAPage'}) and 'itemtype="https://schema.org/FAQPage"' not in raw:
        pairs = faq_pairs(tree, h1)
        if pairs:
            graph.append({'@type': 'FAQPage', 'mainEntity': [
                {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in pairs]})
            info['added'].append('faq')
            info['pairs'] = pairs
    if not graph:
        return None, info
    blob = json.dumps({'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    tag = '<script type="application/ld+json" %s="1">%s</script>\n' % (MARK, blob)
    m = re.search(r'</head\s*>', raw, re.I) or re.search(r'</body\s*>', raw, re.I)
    if not m:
        info['skip'] = 'fragment'
        info['added'] = []
        return None, info
    return raw[:m.start()] + tag + raw[m.start():], info


def run(roots, cfg, dry=False, detail=False):
    if roots and 'served' not in cfg:
        cfg = dict(cfg, served=rewrite_map(roots[0]))
    stats = {'pages': 0, 'complete': 0, 'page': 0, 'crumbs': 0, 'business': 0, 'faq': 0, 'bad_json_pages': 0, 'errors': 0}
    skipped, per_page, seen = {}, [], {}
    files = []
    for root in roots:
        for f in pages(root, cfg):
            files.append((root, f))
    names = {}
    for root, f in files:
        try:
            raw = open(f, encoding='utf-8').read()
        except Exception:
            continue
        rel = os.path.relpath(f, root)
        p = served_path(rel, cfg)
        m = re.search(r'<h1\b[^>]*>(.*?)</h1>', raw, re.S | re.I)
        label = clean(H.unescape(re.sub(r'<[^>]+>', ' ', m.group(1)))) if m else ''
        if not label or len(label) > 60:
            label = p.rstrip('/').split('/')[-1].replace('-', ' ').title()
        names[norm_path(p)] = (label, cfg['url'].rstrip('/') + p)
    for root, f in files:
        rel = os.path.relpath(f, root)
        try:
            raw = open(f, encoding='utf-8', newline='').read()
            new, info = build(raw, rel, cfg, names, dry)
            seen[norm_path(info['path'])] = info['skip']
            if info['skip'] and info['skip'] != 'done before':
                skipped[info['skip']] = skipped.get(info['skip'], 0) + 1
                continue
            stats['pages'] += 1
            if info['bad']:
                stats['bad_json_pages'] += 1
            if not info['added']:
                stats['complete'] += 1
            for k in info['added']:
                stats[k] += 1
            per_page.append((f, info))
            if new is not None and not dry:
                with open(f, 'w', encoding='utf-8', newline='') as out:
                    out.write(new)
        except Exception as e:  # one bad page must not stop the build
            stats['errors'] += 1
            print('schema-fill: could not check %s: %s' % (rel, e))
    sm = sitemap_paths(roots)
    matched = [p for p in sm if p in seen]
    missing = sorted(p for p in sm if p not in seen)
    print('schema-fill: %s pages checked=%d already_complete=%d added_page_info=%d added_breadcrumbs=%d added_business=%d added_faq=%d '
          'pages_with_broken_markup=%d errors=%d skipped=%s' % (cfg['name'], stats['pages'], stats['complete'], stats['page'], stats['crumbs'],
                                                               stats['business'], stats['faq'], stats['bad_json_pages'], stats['errors'], skipped))
    print('schema-fill: sitemap_addresses=%d found_as_files=%d not_found=%d %s' % (len(sm), len(matched), len(missing), missing[:15]))
    stats.update(sitemap=len(sm), matched=len(matched), missing=missing)
    return (stats, per_page) if detail else stats


if __name__ == '__main__':
    try:
        args = [a for a in sys.argv[1:] if a != '--dry']
        cfg = json.load(open(os.path.join(HERE, 'schema.config.json'), encoding='utf-8'))
        run([a for a in (args or ['.']) if os.path.isdir(a)], cfg, dry='--dry' in sys.argv)
    except Exception as e:
        print('schema-fill: stopped without changes: %s' % e)
    sys.exit(0)
