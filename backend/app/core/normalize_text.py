"""文本归一化：清洗外部资料（CSV/PDF/网页）带进来的异常空白字符。"""
import re

# 需要归一化为普通空格的“类空格”，以及需要直接删除的零宽字符
_SPACE_MAP = {
    "\u00a0": " ",  # NO-BREAK SPACE（NBSP，BIRD CSV 里最常见）
    "\u1680": " ",
    "\u2000": " ", "\u2001": " ", "\u2002": " ", "\u2003": " ",
    "\u2004": " ", "\u2005": " ", "\u2006": " ", "\u2007": " ",
    "\u2008": " ", "\u2009": " ", "\u200a": " ",
    "\u202f": " ",  # NARROW NO-BREAK SPACE
    "\u205f": " ",
    "\u3000": " ",  # 全角空格
    "\u200b": "", "\u200c": "", "\u200d": "",  # 零宽字符
    "\u200e": "", "\u200f": "",
    "\ufeff": "",  # BOM
}
_TRANS = str.maketrans(_SPACE_MAP)
_MULTI_SPACE = re.compile(r"[ \t]{2,}")


def normalize_text(value: str | None) -> str:
    """把 NBSP / 全角空格 / 零宽字符归一化为普通空格，并折叠连续空格、去掉行首行尾空白。

    仅用于自然语言说明类文本（语义层、指标口径、表注释），不要用于 SQL 或代码片段。
    """
    if not value:
        return ""
    text = value.translate(_TRANS)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _MULTI_SPACE.sub(" ", text)
    return "\n".join(line.strip() for line in text.split("\n")).strip()
