#!/usr/bin/env python3
"""檢查語言包，並比對既有問題基準。"""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import json
import re
import subprocess
import sys

if __package__:
    from .check_glossary import flatten, read_json, visible
    from .glossary_terms import BARE_SHORTCUT, EXPLICIT_SHORTCUT, PROTECTED, shortcut_term
else:
    from check_glossary import flatten, read_json, visible
    from glossary_terms import BARE_SHORTCUT, EXPLICIT_SHORTCUT, PROTECTED, shortcut_term


ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "scripts/translation-rules.json"
BASELINE = ROOT / "scripts/translation-baseline.json"
RETAINED_ENGLISH = ROOT / "scripts/translation-retained-english.json"
CONSISTENCY_EXEMPTIONS = ROOT / "scripts/translation-consistency-exemptions.json"
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f]")
SHORTCUT_VARIANT = re.compile(r"(?:鍵盤)?快速鍵|捷徑")


def load_rules(path=RULES):
    rules = {}
    for rule in read_json(path):
        rule_id = rule["id"]
        if rule_id in rules:
            raise ValueError(f"規則 ID 重複：{rule_id}")
        if rule["severity"] not in ("error", "warning") or not rule["description"] or not rule["message"]:
            raise ValueError(f"規則資料不完整：{rule_id}")
        for field in ("source", "source_exception", "target", "target_exception"):
            if field in rule:
                ignore_case = field.startswith("source") or rule.get("ignore_case", False)
                rule[field] = re.compile(rule[field], re.I if ignore_case else 0)
        if rule["kind"] in ("regex", "english-case", "truncated", "shortcut", "shortcut-count") and "target" not in rule:
            raise ValueError(f"規則缺少譯文比對模式：{rule_id}")
        if rule["kind"] == "untranslated":
            rule["english_exemptions"] = frozenset(rule["english_exemptions"])
            rule["technical_patterns"] = tuple(map(re.compile, rule["technical_patterns"]))
        rules[rule_id] = rule
    return rules


def matches(rule, key, source, target):
    return (
        key not in rule.get("key_exceptions", ())
        and ("source" not in rule or rule["source"].search(source))
        and ("source_exception" not in rule or not rule["source_exception"].search(source))
        and ("target_exception" not in rule or not rule["target_exception"].search(target))
        and rule["target"].search(target)
    )


def english_case(rule, en, source, target):
    for match in rule["target"].finditer(target):
        word = match[0]
        if word.islower() or (match.start() == 0 and en[:1].isupper() and word.istitle()):
            continue
        if any(mark in target[max(0, match.start() - 2):match.start()] for mark in rule["label_markers"]):
            continue
        if re.search(r"(?<=\S )" + re.escape(word) + r"\b", source):
            continue
        return True
    return False


def simplified(rule, key, target):
    if target == rule["autonyms"].get(key):
        return False
    for char in set(CJK.findall(target)) - set(rule["traditional_exemptions"]):
        if char in rule["simplified_in_cp950"] or not char.encode("cp950", errors="ignore"):
            return True
    return False


def untranslated(rule, key, en, zh):
    if not zh.strip():
        return bool(en.strip())
    if CJK.search(zh) or key.startswith(tuple(rule["key_prefix_exceptions"])):
        return False
    cleaned = PROTECTED.sub(" ", zh).strip()
    if not re.search(r"[A-Za-z]{2,}", cleaned):
        return False
    for pattern in rule["technical_patterns"]:
        if pattern.search(zh.strip()):
            return False
    core = re.sub(r"^[\W\d]+|[\W\d]+$", "", cleaned).strip()
    allowed = rule["english_exemptions"]
    words = re.findall(r"[A-Za-z][A-Za-z0-9/+.-]*", cleaned.lower())
    return (
        cleaned.lower() not in allowed
        and core.lower() not in allowed
        and not all(word.rstrip(".") in allowed for word in words)
    )


def truncated(rule, source, target):
    # 先移除保護區段，句尾可含引號，最後一句也可能沒有句號。
    source = source.replace("\x00", "").strip()
    target = target.replace("\x00", "").strip()
    if len(source) < rule["minimum_source_length"] or not CJK.search(target):
        return False
    if len(target) * 100 >= len(source) * rule["maximum_target_percent"]:
        return False
    en_sentences = re.split(rule["source_sentence_boundary"], source)
    zh_sentences = rule["target"].split(target)
    return len(en_sentences) >= 2 and sum(bool(part.strip()) for part in zh_sentences) == 1


def check_pair(rule, key, en, zh, source, target, preferred_shortcut):
    kind = rule["kind"]
    if kind == "regex":
        return matches(rule, key, source, target)
    if kind == "english-case":
        return english_case(rule, en, source, target)
    if kind == "shortcut":
        return preferred_shortcut == rule["preferred"] and matches(rule, key, source, target)
    if kind == "shortcut-count":
        return matches(rule, key, EXPLICIT_SHORTCUT.sub(" ", source), target)
    if kind == "simplified":
        return simplified(rule, key, target)
    if kind == "untranslated":
        return untranslated(rule, key, en, zh)
    if kind == "truncated":
        return truncated(rule, source, target)
    if kind == "protected":
        return Counter(PROTECTED.findall(en)) != Counter(PROTECTED.findall(zh))
    raise ValueError(f"未知的規則類型：{kind}")


def inconsistent_keys(groups):
    for entries in groups.values():
        counts = Counter(translation for _, translation in entries)
        if len(counts) > 1:
            # entries 按 key 排序。票數相同時用 key 較前的譯法，與 JSON 欄位順序無關。
            preferred = counts.most_common(1)[0][0]
            yield from (key for key, translation in entries if translation != preferred)


def normalize_bare_shortcut(translation, visible_translation):
    for match in reversed(list(SHORTCUT_VARIANT.finditer(visible_translation))):
        start, end = match.span()
        translation = translation[:start] + "捷徑" + translation[end:]
    return translation


def read_consistency_exemptions(data):
    if not isinstance(data, dict):
        raise ValueError("一致性例外清單必須是 key 對應物件的 JSON 物件")
    exemptions = {}
    for key, entry in data.items():
        if not isinstance(entry, dict):
            raise ValueError(f"一致性例外格式有誤：{key}")
        source = entry.get("source")
        target = entry.get("target")
        reason = entry.get("reason")
        if (
            not isinstance(source, str) or not source.strip()
            or not isinstance(target, str) or not target.strip()
            or not isinstance(reason, str) or not reason.strip()
        ):
            raise ValueError(f"一致性例外缺少原文、譯文或理由：{key}")
        exemptions[key] = {"source": source, "target": target, "reason": reason}
    return exemptions


def audit(english, chinese, rules, *, retained_english=None, consistency_exemptions=None):
    retained_english = retained_english or {}
    consistency_exemptions = consistency_exemptions or {}
    findings = set()
    counts = Counter()
    groups = defaultdict(list)
    consistency = [rule for rule in rules.values() if rule["kind"] == "consistency"]
    individual = [rule for rule in rules.values() if rule["kind"] not in ("consistency", "missing")]
    missing = [rule for rule in rules.values() if rule["kind"] == "missing"]

    for key in sorted(english.keys() | chinese.keys()):
        en = english.get(key, "")
        if key not in chinese:
            findings.update((key, rule["id"]) for rule in missing if en.strip())
            continue
        zh = chinese[key]
        # 只有核准的條目沿用完全相同的原文時，才略過這兩項檢查。
        retains_english = en == zh and en == retained_english.get(key, {}).get("source")
        exemption = consistency_exemptions.get(key, {})
        exempt_from_consistency = en == exemption.get("source") and zh == exemption.get("target")
        source, target = visible(en), visible(zh)
        preferred_shortcut = shortcut_term(source)
        for rule in individual:
            if retains_english and rule["kind"] == "untranslated":
                continue
            if check_pair(rule, key, en, zh, source, target, preferred_shortcut):
                if rule["kind"] == "shortcut-count":
                    counts[rule["id"]] += 1
                else:
                    findings.add((key, rule["id"]))
        if consistency and not retains_english and not exempt_from_consistency and en.strip() and zh.strip():
            if BARE_SHORTCUT.search(EXPLICIT_SHORTCUT.sub(" ", source)):
                # 原文有歧義時，兩個譯名視為相等，同句其他用詞仍比對。
                zh = normalize_bare_shortcut(zh, target)
            groups[en].append((key, zh))

    for rule in consistency:
        findings.update((key, rule["id"]) for key in inconsistent_keys(groups))
    return findings, counts


def read_baseline(data):
    if not isinstance(data, dict):
        raise ValueError("基準必須是 key 對應規則 ID 陣列的 JSON 物件")
    pairs = set()
    for key, rule_ids in data.items():
        if not isinstance(rule_ids, list) or not rule_ids or not all(isinstance(rule_id, str) for rule_id in rule_ids):
            raise ValueError(f"基準規則 ID 格式有誤：{key}")
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError(f"基準規則 ID 重複：{key}")
        pairs.update((key, rule_id) for rule_id in rule_ids)
    return pairs


def baseline_at(ref):
    # GitHub 新建 main 分支時，before 為零 SHA，沒有上一個基準。
    if ref == "0" * 40:
        return None
    path = BASELINE.relative_to(ROOT).as_posix()
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
        cwd=ROOT, encoding="utf-8",
    ).strip()
    if not subprocess.check_output(["git", "ls-tree", commit, "--", path], cwd=ROOT):
        return None
    raw = subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=ROOT, encoding="utf-8")
    return read_baseline(json.loads(raw))


def report(findings, baseline, previous, rules, counts, checked):
    new = findings - baseline
    stale = baseline - findings
    added = baseline - previous if previous is not None else set()
    for key, rule_id in sorted(stale):
        print(f"錯誤\t{key}\t{rule_id}\t已無此問題，請移除基準中的這項規則 ID。")
    for key, rule_id in sorted(added):
        print(f"錯誤\t{key}\t{rule_id}\t請移除新增的基準項目並修正譯文。")
    for key, rule_id in sorted(findings):
        rule = rules[rule_id]
        if rule["severity"] == "warning":
            label = "警告（既有）" if (key, rule_id) in baseline else "警告（新增）"
        elif (key, rule_id) in new:
            label = "錯誤（新增）"
        else:
            continue
        print(f"{label}\t{key}\t{rule_id}\t{rule['message']}")

    totals = Counter(rules[rule_id]["severity"] for _, rule_id in findings)
    new_totals = Counter(rules[rule_id]["severity"] for _, rule_id in new)
    print(f"共檢查 {checked} 條。錯誤 {totals['error']} 項（新增 {new_totals['error']}），"
          f"警告 {totals['warning']} 項（新增 {new_totals['warning']}）。")
    print(f"命中 {len({key for key, _ in findings})} 條。基準 {len(baseline)} 筆"
          f"（涵蓋 {len({key for key, _ in baseline})} 條），已修正未移除 {len(stale)} 筆，"
          f"基準新增 {len(added)} 筆。")
    for rule in rules.values():
        if rule["kind"] == "shortcut-count":
            print(f"{rule['description']}：{counts.get(rule['id'], 0)} 條")
    return 1 if new_totals["error"] or stale or added else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--base-ref", help="比對這個 Git commit 的基準，禁止增加項目")
    mode.add_argument("--list-findings", action="store_true", help="以基準的 JSON 格式列出所有命中")
    args = parser.parse_args(argv)
    try:
        rules = load_rules()
        english = flatten(read_json(ROOT / "locales/en-baseline.json"))
        chinese = flatten(read_json(ROOT / "locales/zh-TW.json"))
        findings, counts = audit(
            english,
            chinese,
            rules,
            retained_english=read_json(RETAINED_ENGLISH),
            consistency_exemptions=read_consistency_exemptions(read_json(CONSISTENCY_EXEMPTIONS)),
        )
        if args.list_findings:
            by_key = defaultdict(list)
            for key, rule_id in sorted(findings):
                by_key[key].append(rule_id)
            print(json.dumps(by_key, ensure_ascii=False, indent=2))
            return 0
        baseline = read_baseline(read_json(BASELINE))
        previous = baseline_at(args.base_ref) if args.base_ref else None
        return report(findings, baseline, previous, rules, counts, len(english.keys() | chinese.keys()))
    except (OSError, ValueError, KeyError, TypeError, re.error, subprocess.CalledProcessError) as exc:
        print(f"檢查器無法執行：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
