#!/usr/bin/env python3
"""Generates the accent layer of the WSH colour themes from the stock CSS of the PVE web UI.

Writes www/themes/wsh-accent.css and wsh-accent-dark.css of pve-manager (submodules/pve-manager.patch).
Run it again after a pve-manager, proxmox-widget-toolkit or ExtJS update that changes their colours,
then refresh the patch (see "Refreshing" below).

What it does: it keeps only the declarations of the stock CSS that use a "Proxmox blue", changes each
blue to the accent hue at the same relative luminance (so every stock contrast stays as it was), and
darkens the strong tier (buttons, active tab, menu selection) until white text on it reaches WCAG AA
(4.5:1). The other colour declarations of the same rules and component families are copied after
them, so the cascade order of the stock CSS is kept when the file is loaded after it.

  wsh-accent.css       from ExtJS crisp, ext6-pve.css (stock, without wsh changes) and ext6-pmx.css;
                       the WSH theme files load it after them (pveproxy loads the theme file last)
  wsh-accent-dark.css  from theme-proxmox-dark.css; loaded after it, for the dark look

The stock files come from a PVE node (or the e2e image) with the matching packages:

  crisp.css   /usr/share/javascript/extjs/theme-crisp/resources/theme-crisp-all.css
  pve.css     /usr/share/pve-manager/css/ext6-pve.css (a pve-manager without wsh CSS in it)
  pmx.css     /usr/share/javascript/proxmox-widget-toolkit/css/ext6-pmx.css
  dark.css    /usr/share/javascript/proxmox-widget-toolkit/themes/theme-proxmox-dark.css

Usage: scripts/wsh-theme-accent.py <dir with the four files> <out dir> [--report]
  --report  also print the contrast of the key colour pairs (stock and accent)

Refreshing: with the patch applied to submodules/pve-manager (make apply-patches or patch -p1), copy
the two files to submodules/pve-manager/www/themes/ and regenerate submodules/pve-manager.patch from
the submodule (`git add -N` new files, then `git -c diff.mnemonicPrefix=false -c diff.noprefix=false
diff --diff-algorithm=myers -p > ../pve-manager.patch`).

Adapted from the theme mock's gen.py (palettes teal, indigo, amber); the owner chose teal.
"""
import colorsys
import re
import sys
from pathlib import Path

# teal: hue in degrees, saturation 0..1
HUE, SAT = 176, 0.80
# strong tier: at most this luminance, so white text on it is >= 4.5:1
STRONG_LUM = 0.155
# light tints (selected/hover rows) look neon at full saturation
TINT_SAT = 0.50

HEX = re.compile(r'#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b')
RGB = re.compile(r'rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)')
COLOR_PROPS = re.compile(r'^(color|background(-color|-image)?|border(-(top|right|bottom|left))?(-color)?|'
                         r'box-shadow|outline(-color)?|text-shadow)$')
WORD = re.compile(r'\.x-([a-z]+)')


def lum(rgb):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def is_blue(rgb):
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    return 0.53 <= h <= 0.63 and s >= 0.28 and 0.08 < l < 0.97


def hls_to_rgb255(h, l, s):
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, l, s))


def remap(rgb):
    _, _, src_s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    target = lum(rgb)
    if target < 0.30:
        target = min(target, STRONG_LUM)
    s = min(1.0, SAT * 1.2, SAT * max(0.35, src_s / 0.62))
    if target > 0.45:
        s *= TINT_SAT
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if lum(hls_to_rgb255(HUE / 360, mid, s)) < target:
            lo = mid
        else:
            hi = mid
    return hls_to_rgb255(HUE / 360, (lo + hi) / 2, s)


def hexs(rgb):
    return '#%02x%02x%02x' % rgb


def parse_hex(h):
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def map_value(value, seen):
    changed = False

    def rep_hex(m):
        nonlocal changed
        rgb = parse_hex(m.group(1))
        if not is_blue(rgb):
            return m.group(0)
        changed = True
        new = remap(rgb)
        seen[hexs(rgb)] = hexs(new)
        return hexs(new)

    def rep_rgb(m):
        nonlocal changed
        rgb = tuple(int(m.group(i)) for i in (1, 2, 3))
        if not is_blue(rgb):
            return m.group(0)
        changed = True
        new = remap(rgb)
        seen[hexs(rgb)] = hexs(new)
        a = m.group(4)
        return f'rgba({new[0]},{new[1]},{new[2]},{a})' if a else hexs(new)

    v = HEX.sub(rep_hex, value)
    v = RGB.sub(rep_rgb, v)
    return v, changed


def split_decls(body):
    out, depth, cur = [], 0, ''
    for ch in body:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ';' and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def blocks(css):
    """(prelude, body) of each top-level block; the bodies of @media blocks come back unparsed."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    i, n = 0, len(css)
    while i < n:
        j = css.find('{', i)
        if j < 0:
            return
        prelude = css[i:j].strip()
        depth, k = 1, j + 1
        while k < n and depth:
            if css[k] == '{':
                depth += 1
            elif css[k] == '}':
                depth -= 1
            k += 1
        yield prelude, css[j + 1:k - 1]
        i = k
        while i < n and css[i] in ' \n\r\t':
            i += 1
        if css.startswith('@import', i) or css.startswith('@charset', i):
            i = css.find(';', i) + 1


def gen(css, seen, words=None, keep_all=False, collect=None):
    """In source order: each rule's blue declarations remapped, plus its other colour declarations
    when the rule belongs to a component family that has blues (keep_all: every rule), so the
    stock cascade stays intact when this is loaded after the stock CSS."""
    out = []
    for prelude, body in blocks(css):
        if prelude.startswith('@media'):
            inner = gen(body, seen, words, keep_all, collect)
            if inner:
                out.append(prelude + '{' + ''.join(inner) + '}\n')
            continue
        if prelude.startswith('@'):
            continue
        family = keep_all or (words is not None and any(w in words for w in WORD.findall(prelude)))
        decls, blue = [], False
        for d in split_decls(body):
            if ':' not in d:
                continue
            prop, val = d.split(':', 1)
            prop = prop.strip()
            if 'url(' in val and 'gradient' not in val:
                continue
            nv, ch = map_value(val, seen)
            if ch:
                blue = True
                decls.append(prop + ':' + nv.strip())
            elif family and COLOR_PROPS.match(prop):
                decls.append(prop + ':' + val.strip())
        if blue and collect is not None:
            collect.update(WORD.findall(prelude))
        if decls and (blue or family):
            out.append(prelude + '{' + ';'.join(decls) + '}\n')
    return out


HEADER = """/*
 * wsh-pve: {what} of the WSH colour themes (teal), GENERATED by scripts/wsh-theme-accent.py in
 * wsh-pve from {src}. Do not edit by hand; regenerate it after a pve-manager,
 * proxmox-widget-toolkit or ExtJS update.
 * Every Proxmox blue is changed to hue {hue} at the same relative luminance; the strong tier is
 * darkened until white text on it reaches WCAG AA.
 */
"""


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if len(args) != 2:
        sys.exit(__doc__)
    src, outdir = Path(args[0]), Path(args[1])
    outdir.mkdir(parents=True, exist_ok=True)
    read = lambda f: (src / f).read_text(encoding='utf-8')  # noqa: E731
    light_files = ('crisp.css', 'pve.css', 'pmx.css')
    words = set()
    for f in light_files:
        gen(read(f), {}, collect=words)
    seen_l, seen_d = {}, {}
    light = ''.join(''.join(gen(read(f), seen_l, words=words, keep_all=(f != 'crisp.css'))) for f in light_files)
    dark = ''.join(gen(read('dark.css'), seen_d, keep_all=True))
    for name, what, srcs, body in (
        ('wsh-accent.css', 'the accent layer (light)', 'ExtJS crisp, ext6-pve.css and ext6-pmx.css', light),
        ('wsh-accent-dark.css', 'the accent layer (dark)', 'theme-proxmox-dark.css', dark),
    ):
        (outdir / name).write_text(HEADER.format(what=what, src=srcs, hue=HUE) + body, encoding='utf-8',
                                   newline='\n')
    if '--report' in sys.argv:
        white, text, dark_bg, dark_text = (255, 255, 255), parse_hex('404040'), parse_hex('262626'), parse_hex('f2f2f2')
        pairs = [
            ('light', 'button/tab/strong (white text)', '#3892d4', white, seen_l),
            ('light', 'header/strong (white text)', '#157fcc', white, seen_l),
            ('light', 'selected row (text #404040)', '#c2ddf2', text, seen_l),
            ('light', 'hover row (text #404040)', '#e2eff9', text, seen_l),
            ('dark', 'active tab (text #f2f2f2)', '#0078cf', dark_text, seen_d),
            ('dark', 'tree/menu selection (text #f2f2f2)', '#0060a4', dark_text, seen_d),
            ('dark', 'link on #262626', '#4db5ff', dark_bg, seen_d),
        ]
        for base, what, stock, other, seen in pairs:
            new = seen.get(stock, stock)
            print(f'{base}\t{what}\t{stock} {contrast(parse_hex(stock[1:]), other):.2f}\t'
                  f'{new} {contrast(parse_hex(new[1:]), other):.2f}')


if __name__ == '__main__':
    main()
