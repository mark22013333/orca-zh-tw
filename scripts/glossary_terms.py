"""術語套用與檢查共用的 shortcut 規則。"""
import re


PROTECTED = re.compile(r"`+[^`]*`+|\{\{.*?\}\}|\{[A-Za-z_][\w.]*\}|</?[A-Za-z][^>]*>", re.S)
KEY_COMBINATION = re.compile(
    r"\b(?:keyboard shortcuts?|shortcut keys?|key\s?bindings?|hotkeys?)\b(?![./])", re.I
)
NAVIGATION_SHORTCUT = re.compile(
    r"\b(?:sidebar shortcuts?|shortcuts?(?: back| and activity indicator)?\s+"
    r"(?:in|on|to|from)\s+(?:the\s+)?(?:macOS\s+)?(?:sidebar|menu bar))\b",
    re.I,
)
SHORTCUT_ZH = re.compile(r"(?:鍵盤)?快[捷速]鍵|捷徑")
SHORTCUT_OR_PROTECTED = re.compile(rf"{PROTECTED.pattern}|(?P<term>{SHORTCUT_ZH.pattern})", re.S)


def shortcut_term(source):
    """只從原文明確判定的證據選詞。其餘情境交由維護者定案。"""
    key_combination = KEY_COMBINATION.search(source)
    navigation = NAVIGATION_SHORTCUT.search(KEY_COMBINATION.sub("", source))
    if key_combination and navigation:
        return None
    if key_combination:
        return "快速鍵"
    if navigation:
        return "捷徑"
    return None


def replacement_shortcut(term, preferred):
    if term.endswith("快捷鍵"):
        return preferred or "快速鍵"
    return preferred or term


def normalize_shortcut(zh, source):
    preferred = shortcut_term(PROTECTED.sub("\x00", source))
    return SHORTCUT_OR_PROTECTED.sub(
        lambda match: replacement_shortcut(match["term"], preferred) if match["term"] else match[0],
        zh,
    )
