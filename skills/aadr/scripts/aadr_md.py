"""Dependency-free Markdown to HTML for AADR review pages.

Covers what long documents use: front matter, ATX and setext headings,
paragraphs, emphasis, strikethrough, inline code, fenced and indented code,
block quotes and GitHub alerts, nested and task lists, GFM tables, links,
reference links, images and implicit figures, autolinks, footnotes, rules,
and hard line breaks.

Raw HTML is never passed through. A few attribute-free inline tags (<br>,
<sup>, <sub>, <kbd>, <u>, <mark>, <small>, <ins>, <del>, <b>, <i>, <em>,
<strong>) are kept; everything else is escaped and shows as text. Link
targets are limited to http(s), mailto, fragments, and relative paths;
image sources go through a resolver the caller supplies, so nothing is
embedded that the caller did not allow.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Callable, Optional

__all__ = ["render", "RenderResult", "html_to_text", "split_front_matter"]

PH_OPEN, PH_CLOSE = "\ue000", "\ue001"
PH_RE = re.compile(PH_OPEN + r"(\d+)" + PH_CLOSE)


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def attr(s: str) -> str:
    return html.escape(s, quote=True)


# ---------------------------------------------------------------- front matter

FM_RE = re.compile(r"\A---[ \t]*\n(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.S)


def split_front_matter(text: str):
    """Return (meta dict of top-level scalar keys, body, raw front matter)."""
    m = FM_RE.match(text)
    if not m:
        return {}, text, ""
    meta = {}
    for line in m.group(1).splitlines():
        km = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*?)\s*$", line)
        if km and km.group(2) and not km.group(2).startswith(("|", ">")):
            v = km.group(2)
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            meta[km.group(1)] = v
    return meta, text[m.end():], m.group(1)


# ---------------------------------------------------------------- links

_SAFE_SCHEME = re.compile(r"^(https?:|mailto:)", re.I)
_ANY_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)


def safe_href(url: str) -> Optional[str]:
    u = url.strip()
    probe = re.sub(r"[\x00-\x20\x7f]", "", u)
    if not probe:
        return None
    if probe.startswith("#") or _SAFE_SCHEME.match(probe):
        return u
    if _ANY_SCHEME.match(probe) or probe.startswith("//") or probe.startswith("\\"):
        return None
    return u


def norm_label(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).casefold()


def slugify(text: str) -> str:
    s = re.sub(r"<[^>]+>", "", text)
    s = html.unescape(s).lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.U)
    s = re.sub(r"[\s_]+", "-", s).strip("-")
    return s or "section"


# ---------------------------------------------------------------- inline

_KEEP_TAG = re.compile(
    r"<(/?)(br|sup|sub|kbd|u|mark|small|ins|del|b|i|em|strong)\s*/?>", re.I
)
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
_ESCAPABLE = re.compile(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~])")
_AUTOLINK = re.compile(r"<((?:https?|mailto):[^\s<>]+)>", re.I)
_BARE_URL = re.compile(r"(?<![\w/@=\"'])(https?://[^\s<>\]]*[^\s<>.,:;\"')\]!?*_~])")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)

_EMPH = [
    (re.compile(r"~~(?=\S)(.+?)(?<=\S)~~", re.S), r"<del>\1</del>"),
    (re.compile(r"\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*", re.S), r"<strong><em>\1</em></strong>"),
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", re.S), r"<strong>\1</strong>"),
    (re.compile(r"(?<![\w])__(?=\S)(.+?)(?<=\S)__(?![\w])", re.S), r"<strong>\1</strong>"),
    (re.compile(r"(?<![*\w])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![*\w])", re.S), r"<em>\1</em>"),
    (re.compile(r"(?<![\w])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![\w])", re.S), r"<em>\1</em>"),
]


class _Inline:
    def __init__(self, refs, footnotes, fn_order, resolve_image):
        self.refs = refs
        self.footnotes = footnotes
        self.fn_order = fn_order
        self.resolve_image = resolve_image

    # store items are ("html", s) or ("text", s)
    @staticmethod
    def _ph(store, kind, value):
        store.append((kind, value))
        return f"{PH_OPEN}{len(store) - 1}{PH_CLOSE}"

    @staticmethod
    def restore(s, store, mode="html"):
        for _ in range(12):
            if PH_OPEN not in s:
                break

            def sub(m):
                kind, val = store[int(m.group(1))]
                if kind == "text":
                    return esc(val) if mode == "html" else val
                return val if mode == "html" else re.sub(r"<[^>]+>", "", html.unescape(val))

            s = PH_RE.sub(sub, s)
        return s

    def render(self, text: str) -> str:
        text = text.replace(PH_OPEN, "").replace(PH_CLOSE, "")
        store: list = []
        s = self._prepare(text, store)
        s = self._core(s, store, allow_links=True)
        return self.restore(s, store)

    def _prepare(self, s, store):
        s = _CODE_SPAN.sub(
            lambda m: self._ph(store, "html", "<code>" + esc(_strip_code(m.group(2))) + "</code>"), s
        )
        s = _HTML_COMMENT.sub("", s)
        s = re.sub(r"\\\n", lambda m: self._ph(store, "html", "<br>") + "\n", s)
        s = re.sub(r" {2,}\n", lambda m: self._ph(store, "html", "<br>") + "\n", s)
        s = _ESCAPABLE.sub(lambda m: self._ph(store, "text", m.group(1)), s)
        s = _KEEP_TAG.sub(
            lambda m: self._ph(store, "html", f"<{m.group(1)}{m.group(2).lower()}>"), s
        )
        s = _AUTOLINK.sub(lambda m: self._ph(store, "html", self._anchor_html(esc(m.group(1)), m.group(1), None)), s)
        return s

    def _core(self, s, store, allow_links):
        s = self._links(s, store, allow_links)
        if allow_links:
            s = _BARE_URL.sub(
                lambda m: self._ph(store, "html", self._anchor_html(esc(m.group(1)), m.group(1), None)), s
            )
        s = esc(s)
        for rx, rep in _EMPH:
            s = rx.sub(rep, s)
        return s

    # -- links and images
    def _links(self, s, store, allow_links):
        out = []
        i, n = 0, len(s)
        while i < n:
            c = s[i]
            if c == "!" and i + 1 < n and s[i + 1] == "[":
                is_img, start = True, i + 1
            elif c == "[":
                is_img, start = False, i
            else:
                out.append(c)
                i += 1
                continue
            if not is_img and s.startswith("[^", start):
                m = re.match(r"\[\^([^\]\s]+)\]", s[start:])
                if m and m.group(1) in self.footnotes:
                    out.append(self._ph(store, "html", self._fn_ref(m.group(1))))
                    i = start + m.end()
                    continue
            close = _match_bracket(s, start)
            if close < 0:
                out.append(c)
                i += 1
                continue
            label = s[start + 1 : close]
            j = close + 1
            got = None
            if j < n and s[j] == "(":
                got = _parse_dest(s, j)
            elif j < n and s[j] == "[":
                k = s.find("]", j + 1)
                if k >= 0:
                    key = norm_label(s[j + 1 : k] or label)
                    if key in self.refs:
                        got = (*self.refs[key], k + 1)
            if got is None:
                key = norm_label(label)
                if key in self.refs and not s.startswith("[^", start):
                    got = (*self.refs[key], close + 1)
            if got is None or (not is_img and not allow_links):
                out.append(c)
                i += 1
                continue
            dest, title, end = got
            dest = self.restore(dest, store, mode="raw")
            title = self.restore(title, store, mode="raw") if title else None
            if is_img:
                alt = self.restore(label, store, mode="raw")
                frag = self._img_html(alt, dest, title)
            else:
                inner = self._core(label, store, allow_links=False)
                frag = self._anchor_html(inner, dest, title)
            out.append(self._ph(store, "html", frag))
            i = end
        return "".join(out)

    def _anchor_html(self, inner_html, dest, title):
        href = safe_href(dest)
        if href is None:
            return f'<span class="aadr-link-blocked" title="link removed">{inner_html}</span>'
        t = f' title="{attr(title)}"' if title else ""
        ext = "" if href.startswith("#") else ' target="_blank" rel="noopener noreferrer"'
        return f'<a href="{attr(href)}"{t}{ext}>{inner_html}</a>'

    def _img_html(self, alt, dest, title):
        src = self.resolve_image(dest.strip()) if self.resolve_image else None
        if not src:
            label = alt or dest
            return f'<span class="aadr-img-missing" title="image not embedded">[image: {esc(label)}]</span>'
        t = f' title="{attr(title)}"' if title else ""
        return f'<img src="{attr(src)}" alt="{attr(alt)}"{t} loading="lazy">'

    def _fn_ref(self, name):
        if name not in self.fn_order:
            self.fn_order.append(name)
        num = self.fn_order.index(name) + 1
        fid = attr(slugify(name))
        return (
            f'<sup class="aadr-fnref" id="fnref-{fid}">'
            f'<a href="#fn-{fid}">{num}</a></sup>'
        )


def _strip_code(s):
    s = s.replace("\n", " ")
    if len(s) > 2 and s[0] == " " and s[-1] == " " and s.strip():
        return s[1:-1]
    return s


def _match_bracket(s, start):
    depth = 0
    i = start
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _parse_dest(s, j):
    """s[j] == '('. Return (dest, title, end) or None."""
    n = len(s)
    i = j + 1
    while i < n and s[i] in " \t\n":
        i += 1
    if i < n and s[i] == "<":
        k = s.find(">", i + 1)
        if k < 0:
            return None
        dest = s[i + 1 : k]
        i = k + 1
    else:
        depth = 0
        st = i
        while i < n:
            c = s[i]
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c in " \t\n":
                break
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    break
                depth -= 1
            i += 1
        dest = s[st:i]
    while i < n and s[i] in " \t\n":
        i += 1
    title = None
    if i < n and s[i] in "\"'(":
        closer = ")" if s[i] == "(" else s[i]
        k = s.find(closer, i + 1)
        if k < 0:
            return None
        title = s[i + 1 : k]
        i = k + 1
        while i < n and s[i] in " \t\n":
            i += 1
    if i < n and s[i] == ")":
        return dest, title, i + 1
    return None


# ---------------------------------------------------------------- blocks

RE_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})[ \t]*([^\s`]*)[^`]*$")
RE_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
RE_HR = re.compile(r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
RE_BQ = re.compile(r"^ {0,3}> ?(.*)$")
RE_UL = re.compile(r"^( {0,3})([-+*])([ \t]+|$)(.*)$")
RE_OL = re.compile(r"^( {0,3})(\d{1,9})([.)])([ \t]+|$)(.*)$")
RE_SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
RE_TDELIM = re.compile(r"^ {0,3}\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
RE_REF = re.compile(r"""^ {0,3}\[([^\]^][^\]]*)\]:[ \t]*<?([^\s>]+)>?(?:[ \t]+(?:"([^"]*)"|'([^']*)'|\(([^)]*)\)))?[ \t]*$""")
RE_FNDEF = re.compile(r"^ {0,3}\[\^([^\]\s]+)\]:[ \t]?(.*)$")
RE_TASK = re.compile(r"^\[([ xX])\][ \t]+")
RE_ALERT = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*$", re.I)


def _blank(line):
    return not line.strip()


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _list_marker(line):
    if RE_HR.match(line):
        return None
    m = RE_UL.match(line)
    if m:
        return ("ul", m.group(2), None, len(m.group(1)), len(m.group(1)) + 1, m.group(3), m.group(4))
    m = RE_OL.match(line)
    if m:
        width = len(m.group(1)) + len(m.group(2)) + 1
        return ("ol", m.group(3), int(m.group(2)), len(m.group(1)), width, m.group(4), m.group(5))
    return None


@dataclass
class RenderResult:
    html: str
    title: str
    meta: dict = field(default_factory=dict)
    headings: list = field(default_factory=list)  # (level, text, id)
    warnings: list = field(default_factory=list)


class _Blocks:
    def __init__(self, inline: _Inline):
        self.inline = inline
        self.headings = []
        self.ids = {}

    def _hid(self, text_html):
        base = slugify(text_html)
        k = self.ids.get(base, 0)
        self.ids[base] = k + 1
        return base if k == 0 else f"{base}-{k}"

    def _starts_block(self, line, in_paragraph=True):
        if RE_ATX.match(line) or RE_FENCE.match(line) or RE_HR.match(line) or RE_BQ.match(line):
            return True
        if line.lstrip().startswith("<!--"):
            return True
        lm = _list_marker(line)
        if lm:
            if not in_paragraph:
                return True
            # an empty item or an ordered list not starting at 1 does not interrupt a paragraph
            if lm[6].strip() and (lm[0] == "ul" or lm[2] == 1):
                return True
        return False

    def parse(self, lines, tight=False):
        out = []
        i, n = 0, len(lines)
        while i < n:
            line = lines[i]
            if _blank(line):
                i += 1
                continue
            s = line.lstrip()
            if s.startswith("<!--"):
                rest = line
                while "-->" not in rest and i + 1 < n:
                    i += 1
                    rest = lines[i]
                after = rest.split("-->", 1)[1] if "-->" in rest else ""
                if after.strip():
                    lines = lines[: i] + [after] + lines[i + 1 :]
                    n = len(lines)
                    continue
                i += 1
                continue
            m = RE_FENCE.match(line)
            if m:
                ind, fence, lang = len(m.group(1)), m.group(2), m.group(3)
                body = []
                i += 1
                while i < n:
                    cl = lines[i]
                    cm = re.match(r"^ {0,3}(" + re.escape(fence[0]) + r"{" + str(len(fence)) + r",})[ \t]*$", cl)
                    if cm:
                        i += 1
                        break
                    body.append(cl[min(ind, _indent(cl)):])
                    i += 1
                cls = f' class="language-{attr(lang)}"' if lang else ""
                out.append(f"<pre><code{cls}>{esc(chr(10).join(body))}</code></pre>")
                continue
            m = RE_ATX.match(line)
            if m:
                level = len(m.group(1))
                inner = self.inline.render(m.group(2) or "")
                hid = self._hid(inner)
                self.headings.append((level, _text(inner), hid))
                out.append(f'<h{level} id="{hid}">{inner}</h{level}>')
                i += 1
                continue
            if RE_HR.match(line):
                out.append("<hr>")
                i += 1
                continue
            m = RE_BQ.match(line)
            if m:
                body = []
                while i < n:
                    bm = RE_BQ.match(lines[i])
                    if bm:
                        body.append(bm.group(1))
                    elif not _blank(lines[i]) and body and not _blank(body[-1]) and not self._starts_block(lines[i]):
                        body.append(lines[i])
                    else:
                        break
                    i += 1
                alert = RE_ALERT.match(body[0].strip()) if body else None
                if alert:
                    kind = alert.group(1).lower()
                    inner = self.parse(body[1:])
                    out.append(
                        f'<div class="aadr-callout aadr-callout-{kind}"><p class="aadr-callout-title">'
                        f"{kind.capitalize()}</p>{inner}</div>"
                    )
                else:
                    out.append(f"<blockquote>{self.parse(body)}</blockquote>")
                continue
            lm = _list_marker(line)
            if lm:
                html_list, i = self._list(lines, i)
                out.append(html_list)
                continue
            if _indent(line) >= 4:
                body = []
                while i < n and (_blank(lines[i]) or _indent(lines[i]) >= 4):
                    body.append(lines[i][4:])
                    i += 1
                while body and not body[-1].strip():
                    body.pop()
                out.append(f"<pre><code>{esc(chr(10).join(body))}</code></pre>")
                continue
            if "|" in line and i + 1 < n and RE_TDELIM.match(lines[i + 1]) and "-" in lines[i + 1]:
                html_table, i = self._table(lines, i)
                out.append(html_table)
                continue
            # paragraph (or setext heading)
            para = [line.strip()]
            i += 1
            setext = None
            while i < n:
                nl = lines[i]
                if _blank(nl):
                    break
                sm = RE_SETEXT.match(nl)
                if sm:
                    setext = 1 if sm.group(1)[0] == "=" else 2
                    i += 1
                    break
                if self._starts_block(nl):
                    break
                if "|" in nl and i + 1 < n and RE_TDELIM.match(lines[i + 1]) and "-" in lines[i + 1]:
                    break
                para.append(nl.strip() if not nl.endswith("  ") else nl.lstrip())
                i += 1
            text = "\n".join(para)
            if setext:
                inner = self.inline.render(text)
                hid = self._hid(inner)
                self.headings.append((setext, _text(inner), hid))
                out.append(f'<h{setext} id="{hid}">{inner}</h{setext}>')
                continue
            fig = self._figure(text)
            if fig:
                out.append(fig)
                continue
            inner = self.inline.render(text)
            out.append(inner if tight else f"<p>{inner}</p>")
        return "\n".join(out)

    def _figure(self, text):
        m = re.fullmatch(r"!\[([^\]]*)\]\(([^)]*)\)", text.strip())
        if not m:
            return None
        img = self.inline.render(text.strip())
        if "<img" not in img:
            return None
        cap = self.inline.render(m.group(1)) if m.group(1).strip() else ""
        cap_html = f"<figcaption>{cap}</figcaption>" if cap else ""
        return f"<figure>{img}{cap_html}</figure>"

    def _list(self, lines, i):
        n = len(lines)
        first = _list_marker(lines[i])
        kind, char, start = first[0], first[1], first[2]
        items = []
        loose = False
        while i < n:
            lm = _list_marker(lines[i])
            if not lm or lm[0] != kind or lm[1] != char:
                break
            _, _, _, ind, width, spaces, content = lm
            sp = len(spaces.replace("\t", "    "))
            content_indent = ind + width + (sp if 1 <= sp <= 4 else 1)
            body = [content if sp <= 4 else " " * (sp - 1) + content]
            i += 1
            saw_blank = False
            inner_blank = False
            while i < n:
                l2 = lines[i]
                if _blank(l2):
                    body.append("")
                    saw_blank = True
                    i += 1
                    continue
                if _indent(l2) >= content_indent:
                    if saw_blank:
                        inner_blank = True
                    body.append(l2[content_indent:])
                    saw_blank = False
                    i += 1
                    continue
                if saw_blank:
                    break
                if _list_marker(l2) or self._starts_block(l2, in_paragraph=False):
                    break
                body.append(l2.strip())
                i += 1
            trailing = 0
            while body and body[-1] == "":
                body.pop()
                trailing += 1
            if inner_blank and _has_blank_between_blocks(body):
                loose = True
            if trailing and i < n:
                nxt = _list_marker(lines[i])
                if nxt and nxt[0] == kind and nxt[1] == char:
                    loose = True
            items.append(body)
        parts = []
        for body in items:
            check = ""
            if body and RE_TASK.match(body[0]):
                done = RE_TASK.match(body[0]).group(1).lower() == "x"
                body = [RE_TASK.sub("", body[0], count=1)] + body[1:]
                check = f'<input type="checkbox" disabled{" checked" if done else ""}> '
            inner = self.parse(body, tight=not loose)
            cls = ' class="aadr-task"' if check else ""
            parts.append(f"<li{cls}>{check}{inner}</li>")
        if kind == "ol":
            st = f' start="{start}"' if start != 1 else ""
            return f"<ol{st}>\n" + "\n".join(parts) + "\n</ol>", i
        return "<ul>\n" + "\n".join(parts) + "\n</ul>", i

    def _table(self, lines, i):
        header = _cells(lines[i])
        aligns = []
        for c in _cells(lines[i + 1]):
            c = c.strip()
            if c.startswith(":") and c.endswith(":"):
                aligns.append("center")
            elif c.endswith(":"):
                aligns.append("right")
            elif c.startswith(":"):
                aligns.append("left")
            else:
                aligns.append(None)
        i += 2
        rows = []
        while i < len(lines) and not _blank(lines[i]) and "|" in lines[i]:
            rows.append(_cells(lines[i]))
            i += 1
        ncol = len(header)

        def cell(tag, text, k):
            a = aligns[k] if k < len(aligns) else None
            style = f' style="text-align:{a}"' if a else ""
            return f"<{tag}{style}>{self.inline.render(text.strip())}</{tag}>"

        head = "".join(cell("th", header[k], k) for k in range(ncol))
        body = []
        for r in rows:
            r = (r + [""] * ncol)[:ncol]
            body.append("<tr>" + "".join(cell("td", r[k], k) for k in range(ncol)) + "</tr>")
        tbody = f"<tbody>{''.join(body)}</tbody>" if body else ""
        return f'<div class="aadr-table"><table><thead><tr>{head}</tr></thead>{tbody}</table></div>', i


def _has_blank_between_blocks(body):
    seen_text = False
    blank = False
    for l in body:
        if l == "":
            if seen_text:
                blank = True
        else:
            if blank and _indent(l) == 0 and not _list_marker(l):
                return True
            if blank and _indent(l) == 0:
                return True
            seen_text = True
            blank = False
    return False


def _cells(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells, cur, i = [], [], 0
    in_code = False
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            cur.append("|")
            i += 2
            continue
        if c == "`":
            in_code = not in_code
        if c == "|" and not in_code:
            cells.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    cells.append("".join(cur))
    return cells


def _text(fragment_html):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment_html)).strip()


# ---------------------------------------------------------------- public API


def _collect_defs(lines):
    refs, footnotes, keep = {}, {}, []
    i, n = 0, len(lines)
    in_fence = None
    while i < n:
        line = lines[i]
        fm = RE_FENCE.match(line)
        if fm and in_fence is None:
            in_fence = fm.group(2)[0]
        elif in_fence and re.match(r"^ {0,3}" + re.escape(in_fence) + r"{3,}[ \t]*$", line):
            in_fence = None
            keep.append(line)
            i += 1
            continue
        if in_fence:
            keep.append(line)
            i += 1
            continue
        m = RE_FNDEF.match(line)
        if m:
            name, body = m.group(1), [m.group(2)]
            i += 1
            while i < n:
                l2 = lines[i]
                if _blank(l2):
                    if i + 1 < n and _indent(lines[i + 1]) >= 4:
                        body.append("")
                        i += 1
                        continue
                    break
                if _indent(l2) >= 4:
                    body.append(l2[4:])
                    i += 1
                    continue
                break
            footnotes[name] = body
            continue
        m = RE_REF.match(line)
        if m:
            key = norm_label(m.group(1))
            title = m.group(3) or m.group(4) or m.group(5)
            refs.setdefault(key, (m.group(2), title))
            i += 1
            continue
        keep.append(line)
        i += 1
    return refs, footnotes, keep


def render(
    text: str,
    resolve_image: Optional[Callable[[str], Optional[str]]] = None,
    fallback_title: str = "Document",
) -> RenderResult:
    """Render Markdown text to an HTML fragment."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    meta, body, _ = split_front_matter(text)
    lines = [l.expandtabs(4).rstrip("\n") for l in body.split("\n")]
    refs, footnotes, lines = _collect_defs(lines)
    fn_order: list = []
    inline = _Inline(refs, footnotes, fn_order, resolve_image)
    blocks = _Blocks(inline)
    out = blocks.parse(lines)
    if fn_order:
        items = []
        k = 0
        while k < len(fn_order):  # footnote bodies may reference further footnotes
            name = fn_order[k]
            fid = attr(slugify(name))
            inner = _Blocks(inline).parse(footnotes[name], tight=True)
            items.append(
                f'<li id="fn-{fid}">{inner} <a class="aadr-fnback" href="#fnref-{fid}" '
                f'aria-label="Back to text">&#8617;</a></li>'
            )
            k += 1
        out += '\n<section class="aadr-footnotes"><ol>' + "".join(items) + "</ol></section>"
    title = meta.get("title") or next((t for lv, t, _ in blocks.headings if lv == 1), None) or fallback_title
    return RenderResult(html=out, title=title, meta=meta, headings=blocks.headings)


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "pre", "blockquote", "figcaption", "td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(fragment: str) -> str:
    p = _TextOnly()
    p.feed(fragment)
    p.close()
    return re.sub(r"\s+", " ", "".join(p.parts)).strip()
