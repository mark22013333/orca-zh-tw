"""術語套用與檢查共用的 shortcut 規則。"""
import re


PROTECTED = re.compile(r"`+[^`]*`+|\{\{.*?\}\}|\{[A-Za-z_][\w.]*\}|</?[A-Za-z][^>]*>", re.S)
EXPLICIT_SHORTCUT = re.compile(
    r"\b(?:(?P<keyboard>keyboard\s+shortcuts?|shortcut\s+keys?|key\s?bindings?|hotkeys?)|"
    r"(?P<navigation>(?:app(?:lication)?|desktop|sidebar)\s+shortcuts?))\b(?!\.\w|/)",
    re.I,
)
BARE_SHORTCUT = re.compile(r"\bshortcuts?\b", re.I)
SHORTCUT_ZH = re.compile(r"(?:鍵盤)?快[捷速]鍵|捷徑")
SHORTCUT_OR_PROTECTED = re.compile(rf"{PROTECTED.pattern}|(?P<term>{SHORTCUT_ZH.pattern})", re.S)


def shortcut_term(source):
    """只從原文明確判定的證據選詞。其餘情境交由維護者定案。"""
    senses = {match.lastgroup for match in EXPLICIT_SHORTCUT.finditer(source)}
    if len(senses) != 1 or BARE_SHORTCUT.search(EXPLICIT_SHORTCUT.sub(" ", source)):
        return None
    return "快速鍵" if "keyboard" in senses else "捷徑"


def normalize_shortcut(zh, source):
    preferred = shortcut_term(PROTECTED.sub("\x00", source))
    if preferred is None:
        return zh
    return SHORTCUT_OR_PROTECTED.sub(
        lambda match: preferred if match["term"] else match[0],
        zh,
    )
