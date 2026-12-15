#!/bin/zsh
# Checks, stages and promotes builds of the Data & AI progress website
# (progress-site skill, references/site.md). One script, so a headless run can be
# allowed exactly these steps instead of node, Chrome, python and cp in general.
#
#   site-check.sh stage   <source index.html> <run folder>
#       copies the source to <run folder>/index.html (the copy to edit) and to
#       <run folder>/index.orig.html (the base for the diff); prints both paths
#   site-check.sh check   <index.html> <run folder>
#       SYNTAX: node --check on the page's largest <script>
#       EMDASH: em dashes in the file (must be 0)
#       JSERR:  script errors while headless Chrome renders it (must be 0)
#       VIEWS:  writes <run folder>/views/<id>.txt, each page's rendered text at
#               default settings, and <run folder>/shots/<id>.png at 1300px wide
#       PLACEHOLDERS: data-o elements whose static text differs from what the
#               script renders into them (must be 0)
#       LEADS:  page leads over 65 words, the house length being about 60 (must
#               be 0; Nitin's ask, 13 Dec 2026: leads are condensed on every build)
#       FORMAT: one shape per element (must be 0; Nitin's ask, 13 Dec 2026: "keep
#               formatting consistent throughout the table"): no inline style on a
#               lead or h1, and in each list and each table column every item ends
#               the same way, with a full stop or without
#       PUBLISH: copies the file to <run folder>/publish/index.html for publish_files
#   site-check.sh sync    <index.html> <run folder>
#       after check: writes the rendered text into each mismatched data-o element
#   site-check.sh phone   <index.html> <run folder> <view id>...
#       writes <run folder>/phone/<id>.png: each page laid out 390px wide, inside an
#       iframe, since headless Chrome will not open a window narrower than about
#       500px and a narrower --window-size only crops a wider layout
#   site-check.sh promote <built index.html> <source index.html>
#       backs the source up beside itself (index.bak-<stamp>.html), then copies the
#       build over it
#
# Exit 0 when every check passes, 1 when one fails, 2 on bad arguments.
set -eu

CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
cmd="${1:-}"

case "$cmd" in
stage)
  [[ $# -eq 3 && -f "$2" ]] || { echo "usage: site-check.sh stage <source index.html> <run folder>" >&2; exit 2; }
  mkdir -p "$3"
  cp "$2" "$3/index.html"
  cp "$2" "$3/index.orig.html"
  echo "STAGED $3/index.html"
  echo "BASE $3/index.orig.html"
  ;;

check)
  [[ $# -eq 3 && -f "$2" ]] || { echo "usage: site-check.sh check <index.html> <run folder>" >&2; exit 2; }
  src="${2:A}"; out="${3:A}"
  mkdir -p "$out/views" "$out/shots" "$out/publish"
  fail=0

  python3 -I - "$src" "$out/page.js" <<'PY'
import re, sys
s = open(sys.argv[1], encoding="utf-8").read()
scripts = re.findall(r"<script>(.*?)</script>", s, re.S)
open(sys.argv[2], "w", encoding="utf-8").write(max(scripts, key=len) if scripts else "")
PY
  if node --check "$out/page.js" 2>"$out/syntax.txt"; then echo "SYNTAX ok"; else echo "SYNTAX fail (see $out/syntax.txt)"; fail=1; fi

  em=$(grep -o $'—' "$src" | wc -l | tr -d ' ')
  echo "EMDASH $em"; [[ "$em" == 0 ]] || fail=1

  "$CHROME" --headless=new --disable-gpu --enable-logging=stderr --v=0 --virtual-time-budget=4000 \
    --dump-dom "file://$src#home" >"$out/dom.html" 2>"$out/chrome.txt" || true
  jserr=$(grep -E "Uncaught|CONSOLE.*[Ee]rror" "$out/chrome.txt" | grep -v -i "CVDisplayLink" | wc -l | tr -d ' ')
  echo "JSERR $jserr"; [[ "$jserr" == 0 ]] || { grep -E "Uncaught|CONSOLE.*[Ee]rror" "$out/chrome.txt" | head -5; fail=1; }

  python3 -I - "$out/dom.html" "$out/views" <<'PY'
import html, re, sys
from html.parser import HTMLParser
dom = open(sys.argv[1], encoding="utf-8").read()
outdir = sys.argv[2]
SKIP = {"script", "style", "svg"}
class P(HTMLParser):
    def __init__(self):
        super().__init__(); self.view = None; self.depth = 0; self.skip = 0; self.buf = {}
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section" and "view" in (a.get("class") or "").split() and a.get("data-v") and "${" not in a["data-v"]:
            self.view = a["data-v"]; self.depth = 0; self.buf.setdefault(self.view, [])
        if self.view is not None:
            if tag == "section": self.depth += 1
            if tag in SKIP: self.skip += 1
            if tag in ("p", "li", "tr", "h1", "h2", "h3", "figcaption", "div"): self.buf[self.view].append("\n")
            if tag in ("td", "th"): self.buf[self.view].append(" | ")
    def handle_endtag(self, tag):
        if self.view is None: return
        if tag in SKIP and self.skip: self.skip -= 1
        if tag == "section":
            self.depth -= 1
            if self.depth == 0: self.view = None
    def handle_data(self, d):
        if self.view is not None and not self.skip: self.buf[self.view].append(d)
p = P(); p.feed(dom)
for v, parts in p.buf.items():
    text = re.sub(r"[ \t]+", " ", "".join(parts))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    open(f"{outdir}/{v}.txt", "w", encoding="utf-8").write(text + "\n")
print(f"VIEWS {len(p.buf)}")
PY

  python3 -I - "$src" "$out/dom.html" "$out/placeholders.txt" <<'PY' || fail=1
import html, re, sys
# Static text inside each data-o element must match what calc() renders into it,
# so the page reads right before its script runs and in any copy without it.
pat = re.compile(r'(<([a-z0-9]+)\b[^>]*?\bdata-o="([^"]+)"[^>]*>)(.*?)(</\2>)', re.S)
def items(t):
    sc = [(m.start(), m.end()) for m in re.finditer(r"<script\b.*?</script>", t, re.S)]
    return [(m.group(3), m.group(4)) for m in pat.finditer(t) if not any(a <= m.start() < b for a, b in sc)]
norm = lambda x: html.unescape(re.sub(r"\s+", " ", x)).strip()
A = items(open(sys.argv[1], encoding="utf-8").read()); B = items(open(sys.argv[2], encoding="utf-8").read())
bad = [f"{a[0]}: {norm(a[1])!r} renders as {norm(b[1])!r}" for a, b in zip(A, B) if norm(a[1]) != norm(b[1])]
if len(A) != len(B): bad.insert(0, f"element count {len(A)} static vs {len(B)} rendered")
open(sys.argv[3], "w", encoding="utf-8").write("\n".join(bad) + "\n")
print(f"PLACEHOLDERS {len(bad)}" + (f" (see {sys.argv[3]}; fix with: site-check.sh sync)" if bad else ""))
sys.exit(1 if bad else 0)
PY

  python3 -I - "$src" <<'PY' || fail=1
import html, re, sys
# Each page's lead: two or three sentences, about 60 words (references/site.md).
s = open(sys.argv[1], encoding="utf-8").read()
long = []
for m in re.finditer(r'<section class="view" data-v="([^"]+)"(.*?)(?=<section class="view"|</main>)', s, re.S):
    for l in re.finditer(r'<p class="lead"[^>]*>(.*?)</p>', m.group(2), re.S):
        n = len(html.unescape(re.sub(r"<[^>]+>", "", l.group(1))).split())
        if n > 65: long.append(f"{m.group(1)} {n} words")
print(f"LEADS {len(long)}" + (f" over 65 words: {', '.join(long)}" if long else ""))
sys.exit(1 if long else 0)
PY

  python3 -I - "$src" <<'PY' || fail=1
import html, re, sys
# One shape per element (references/site.md, Look): no inline style on a page head,
# and every item of a list, and every cell of a table column, ends the same way.
s = open(sys.argv[1], encoding="utf-8").read()
def plain(x):
    x = re.sub(r'<button[^>]*class="fn"[^>]*>.*?</button>|<sup>.*?</sup>', "", x, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip()
out = []
for m in re.finditer(r'<(p class="lead"|h1)[^>]*style=', s):
    out.append(f"inline style on {m.group(1)}: set it in the shared CSS rule")
for m in re.finditer(r'<section class="view" data-v="([^"]+)"(.*?)(?=<section class="view"|</main>)', s, re.S):
    v, body = m.group(1), m.group(2)
    for L in re.finditer(r'<(ul|ol)( class="[^"]*")?>(.*?)</\1>', body, re.S):
        ends = []
        for it in re.findall(r'<li[^>]*>(.*?)</li>', L.group(3), re.S):
            lab = re.search(r'<label[^>]*>(.*?)</label>', it, re.S)
            t = plain(lab.group(1) if lab else re.sub(r'<(ul|ol).*', '', it, flags=re.S))
            if len(t.split()) >= 4: ends.append(t[-1] in '.?!')
        if len(ends) >= 3 and 0 < sum(ends) < len(ends):
            out.append(f"{v} list{L.group(2) or ''}: {sum(ends)} of {len(ends)} items end with a full stop")
    for n, T in enumerate(re.finditer(r'<tbody>(.*?)</tbody>', body, re.S), 1):
        cols = {}
        for r in re.findall(r'<tr[^>]*>(.*?)</tr>', T.group(1), re.S):
            for i, c in enumerate(re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)):
                t = plain(c)
                if len(t.split()) >= 6: cols.setdefault(i, []).append(t[-1] in '.?!')
        for i, e in cols.items():
            if 0 < sum(e) < len(e):
                out.append(f"{v} table {n} column {i + 1}: {sum(e)} of {len(e)} cells end with a full stop")
print(f"FORMAT {len(out)}" + "".join("\n  " + o for o in out))
sys.exit(1 if out else 0)
PY

  for v in $(grep -o 'data-v="[a-z0-9-]*"' "$src" | sed 's/data-v="//; s/"//' | sort -u); do
    "$CHROME" --headless=new --disable-gpu --hide-scrollbars --window-size=1300,3600 --virtual-time-budget=3000 \
      --screenshot="$out/shots/$v.png" "file://$src#$v" >/dev/null 2>&1 || echo "SHOT fail $v"
  done
  echo "SHOTS $(ls "$out/shots" | wc -l | tr -d ' ') in $out/shots"

  cp "$src" "$out/publish/index.html"
  echo "PUBLISH $out/publish/index.html"
  [[ "$fail" == 0 ]] && echo "CHECKS pass" || echo "CHECKS fail"
  exit $fail
  ;;

sync)
  [[ $# -eq 3 && -f "$2" && -f "$3/dom.html" ]] || { echo "usage: site-check.sh sync <index.html> <run folder>  (after check)" >&2; exit 2; }
  python3 -I - "${2:A}" "${3:A}/dom.html" <<'PY'
import html, re, sys
pat = re.compile(r'(<([a-z0-9]+)\b[^>]*?\bdata-o="([^"]+)"[^>]*>)(.*?)(</\2>)', re.S)
def items(t):
    sc = [(m.start(), m.end()) for m in re.finditer(r"<script\b.*?</script>", t, re.S)]
    return [(m.start(4), m.end(4), m.group(3), m.group(4)) for m in pat.finditer(t) if not any(a <= m.start() < b for a, b in sc)]
norm = lambda x: html.unescape(re.sub(r"\s+", " ", x)).strip()
s = open(sys.argv[1], encoding="utf-8").read()
A = items(s); B = items(open(sys.argv[2], encoding="utf-8").read())
if len(A) != len(B) or any(a[2] != b[2] for a, b in zip(A, B)):
    sys.exit("SYNC refused: static and rendered data-o elements do not line up")
n = 0
for a, b in sorted(zip(A, B), key=lambda x: -x[0][0]):
    if norm(a[3]) != norm(b[3]) and "<" not in a[3]:
        s = s[:a[0]] + b[3] + s[a[1]:]; n += 1
open(sys.argv[1], "w", encoding="utf-8").write(s)
print(f"SYNCED {n} placeholders; run check again")
PY
  ;;

promote)
  [[ $# -eq 3 && -f "$2" && -f "$3" ]] || { echo "usage: site-check.sh promote <built index.html> <source index.html>" >&2; exit 2; }
  bak="${3:h}/index.bak-$(date +%Y%m%d-%H%M%S).html"
  cp "$3" "$bak"
  cp "$2" "$3"
  echo "PROMOTED $3 (backup $bak)"
  ;;

phone)
  [[ $# -ge 4 && -f "$2" ]] || { echo "usage: site-check.sh phone <index.html> <run folder> <view id>..." >&2; exit 2; }
  src="${2:A}"; out="$3"; shift 3
  mkdir -p "$out/phone"
  for v in "$@"; do
    [[ "$v" =~ '^[a-z0-9-]+$' ]] || { echo "PHONE bad view id: $v" >&2; exit 2; }
    print -r -- "<!DOCTYPE html><html><body style=\"margin:0;background:#000\"><iframe src=\"file://$src#$v\" style=\"width:390px;height:6000px;border:0\"></iframe></body></html>" >"$out/phone/$v.html"
    "$CHROME" --headless=new --disable-gpu --hide-scrollbars --window-size=600,6000 --virtual-time-budget=4000 \
      --allow-file-access-from-files --screenshot="$out/phone/$v.png" "file://${out:A}/phone/$v.html" >/dev/null 2>&1 || echo "PHONE fail $v"
  done
  echo "PHONE $(ls "$out/phone" | grep -c '\.png$') in $out/phone (the page is the left 390px)"
  ;;

*)
  sed -n '2,/^set -eu/p' "$0" | grep '^#' | sed 's/^# \{0,1\}//'
  exit 2
  ;;
esac
