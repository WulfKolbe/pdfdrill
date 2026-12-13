"""Print src/pdfreader/texsymbols.py: a symbol font's glyph name -> the LaTeX command that sets it.

The font's AFM says which glyph stands at which code, LaTeX's packages say which command that code is
(`\\DeclareMathSymbol{\\boxtimes}{\\mathbin}{AMSa}{"02}`). Only LaTeX's own commands and amssymb's are written.

    python3 tools/gen_texsymbols.py > src/pdfreader/texsymbols.py
"""
import re
import subprocess

# the sign is drawn together with another glyph (`\\not`, `\\mapstochar`, `\\hookrightarrow`, `©`): never a sign of its own
PARTS = {"negationslash", "circlecopyrt", "arrowhookleft", "arrowhookright", "axisshort", "mapsto"}
FONTS = [  # class, AFM, the packages that declare it, their name of the font
    ("AMSa", "msam10.afm", ("amsfonts.sty", "amssymb.sty"), "AMSa"),
    ("AMSb", "msbm10.afm", ("amsfonts.sty", "amssymb.sty"), "AMSb"),
    ("symbols", "cmsy10.afm", ("fontmath.ltx",), "symbols"),
    ("letters", "cmmi10.afm", ("fontmath.ltx",), "letters"),
    ("symbolsC", "txsyc.afm", ("txfonts.sty",), "symbolsC"),
    ("newtx", "txsys.afm", ("newtxmath.sty",), "symbols"),
]


def read(name):
    path = subprocess.run(["kpsewhich", name], capture_output=True, text=True).stdout.strip()
    return open(path, errors="replace").read() if path else ""


def declared(files, fam):
    """code -> the commands declared for it, in order"""
    out = {}
    for f in files:
        text = re.sub(r"(?<!\\)%.*", "", read(f))
        for cmd, font, num in re.findall(
                r"DeclareMathSymbol\s*\{?\s*(\\[A-Za-z]+)\s*\}?\s*\{?\s*\\?\w+\s*\}?\s*\{\s*(\w+)\s*\}\s*\{\s*([^}]+?)\s*\}", text):
            if font == fam:
                code = int(num[1:], 16) if num[0] == '"' else int(num[1:], 8) if num[0] == "'" else int(num)
                out.setdefault(code, []).append(cmd)
    return out


def tables():
    known = {c for fam in ("AMSa", "AMSb") for v in declared(("amsfonts.sty", "amssymb.sty"), fam).values() for c in v}
    known |= {c for fam in ("symbols", "letters") for v in declared(("fontmath.ltx",), fam).values() for c in v}
    known |= {r"\doteq"}
    out = {}
    for cls, afm, files, fam in FONTS:
        names = {int(a): b for a, b in re.findall(r"^C\s+(\d+)\s*;.*?N\s+(\S+)", read(afm), re.M)}
        tab = {}
        for code, cmds in sorted(declared(files, fam).items()):
            cmds = [c for c in cmds if c in known]
            if cmds and code in names and names[code] not in PARTS and len(names[code]) > 1:
                tab[names[code]] = cmds[0]
        out[cls] = tab
    return out


if __name__ == "__main__":
    print('"""Glyph name -> LaTeX command, per symbol font. Written by tools/gen_texsymbols.py; do not edit."""\n')
    print("SYMBOLS = {")
    for cls, tab in tables().items():
        print(f'    "{cls}": {{')
        line = "       "
        for n, c in tab.items():
            item = f' "{n}": r"{c}",'
            if len(line) + len(item) > 118:
                print(line)
                line = "       "
            line += item
        print(line + "\n    },")
    print("}")
