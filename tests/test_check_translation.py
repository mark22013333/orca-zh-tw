import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_translation as checker


class TranslationRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = checker.load_rules()
        cls.examples = json.loads(
            Path(__file__).with_name("translation-rule-examples.json").read_text(encoding="utf-8")
        )

    def audit(self, rule_id, english, chinese):
        return checker.audit(english, chinese, {rule_id: self.rules[rule_id]})

    def test_each_rule_has_a_rejected_and_an_accepted_example(self):
        separate_cases = {"shortcut:bare-count", "consistency", "missing"}
        self.assertEqual(set(self.rules) - separate_cases, set(self.examples))
        for rule_id, (en, bad, good) in self.examples.items():
            with self.subTest(rule=rule_id):
                self.assertEqual(self.audit(rule_id, {"item": en}, {"item": bad})[0], {("item", rule_id)})
                self.assertFalse(self.audit(rule_id, {"item": en}, {"item": good})[0])

    def test_missing_translation(self):
        rule_id = "missing"
        self.assertEqual(self.audit(rule_id, {"item": "Open"}, {})[0], {("item", rule_id)})
        self.assertFalse(self.audit(rule_id, {"item": "Open"}, {"item": "開啟"})[0])
        self.assertFalse(self.audit(rule_id, {"item": ""}, {})[0])

    def test_untranslated_excludes_products_programming_examples_and_language_names(self):
        rule_id = "untranslated"
        for key, value in (
            ("item", "GitHub"), ("item", "role="), ("item", "osc 52"),
            ("item", "lin_api_..."), ("item", "`npm install`"), ("item", ".card[title] .link"),
            ("settings.appearance.language.spanish", "Español"),
        ):
            with self.subTest(value=value):
                self.assertFalse(self.audit(rule_id, {key: value}, {key: value})[0])
        for value in ("Loading...", "Open https://example.org to continue.", "", " "):
            with self.subTest(value=value):
                self.assertEqual(self.audit(rule_id, {"item": "Open"}, {"item": value})[0], {("item", rule_id)})

    def test_retained_english_is_limited_to_listed_keys(self):
        exemptions = checker.read_json(checker.RETAINED_ENGLISH)
        for key, entry in exemptions.items():
            with self.subTest(key=key):
                en = {key: entry["source"], "unlisted": entry["source"]}
                findings, _ = checker.audit(en, en, self.rules, retained_english=exemptions)
                self.assertEqual(findings, {("unlisted", "untranslated")})

    def test_retained_english_does_not_influence_consistency(self):
        exemptions = checker.read_json(checker.RETAINED_ENGLISH)
        key = "accounts.antigravity.locationGlobal"
        english = dict.fromkeys((key, "translated", "unlisted"), "global")
        chinese = {**english, "translated": "全域"}
        findings, _ = checker.audit(english, chinese, self.rules, retained_english=exemptions)
        self.assertEqual(findings, {("unlisted", "untranslated"), ("unlisted", "consistency")})

    def test_retained_english_requires_exact_source_and_target(self):
        exemptions = checker.read_json(checker.RETAINED_ENGLISH)
        key = "accounts.antigravity.locationGlobal"
        for source, target in (("Global", "Global"), ("Global", "global"), ("global", "other"), ("global", "")):
            with self.subTest(source=source, target=target):
                findings, _ = checker.audit({key: source}, {key: target}, self.rules, retained_english=exemptions)
                self.assertEqual(findings, {(key, "untranslated")})

        english = {"a": "Global", key: "Global"}
        chinese = {"a": "全域", key: "Global"}
        findings, _ = checker.audit(english, chinese, self.rules, retained_english=exemptions)
        self.assertEqual(findings, {(key, "untranslated"), (key, "consistency")})

    def test_retained_english_still_requires_translation_entry(self):
        exemptions = checker.read_json(checker.RETAINED_ENGLISH)
        key = "accounts.antigravity.locationGlobal"
        findings, _ = checker.audit({key: "global"}, {}, self.rules, retained_english=exemptions)
        self.assertEqual(findings, {(key, "missing")})

    def test_simplified_language_name_exemption_is_exact(self):
        rule_id = "simplified"
        key = "settings.appearance.language.chinese"
        english = {key: "简体中文"}
        self.assertFalse(self.audit(rule_id, english, {key: "中文（简体）"})[0])
        self.assertEqual(self.audit(rule_id, english, {key: "请选择中文（简体）"})[0], {(key, rule_id)})

    def test_ignores_protected_segments_and_narrows_context_exceptions(self):
        en = {"item": "Enable the client with `software` and {{name}}."}
        zh = {"item": "用戶端使用 `軟件` 和 {{设置}}。"}
        for rule_id in ("mainland:軟件", "mainland:用戶", "simplified"):
            self.assertFalse(self.audit(rule_id, en, zh)[0])
        self.assertEqual(self.audit("protected", en, zh)[0], {("item", "protected")})
        self.assertFalse(self.audit("term:agent-proxy", {"item": "Agent proxy"}, {"item": "agent 代理"})[0])
        self.assertFalse(self.audit("term:usage-resource", {"item": "Disk usage"}, {"item": "磁碟使用量"})[0])
        self.assertFalse(self.audit("glossary:connect-外部服務用連線",
                                    {"item": "Connect to the GitHub server"}, {"item": "連線至 GitHub 伺服器"})[0])

    def test_shortcut_with_no_explicit_context_is_counted_only(self):
        rule_id = "shortcut:bare-count"
        en = {"a": "Open shortcut", "b": "Keyboard shortcut", "c": "Sidebar shortcut"}
        zh = {"a": "開啟快速鍵", "b": "快速鍵", "c": "捷徑"}
        findings, counts = checker.audit(en, zh, self.rules)
        self.assertFalse(findings)
        self.assertEqual(counts[rule_id], 1)
        self.assertFalse(self.audit(rule_id, {"a": "Open shortcut"}, {"a": "開啟捷徑"})[1])
        self.assertEqual(self.audit("mainland:快捷鍵", {"a": "Shortcut"}, {"a": "快捷鍵"})[0],
                         {("a", "mainland:快捷鍵")})

    def test_consistency_uses_majority_and_breaks_ties_by_key(self):
        rule_id = "consistency"
        english = {"c": "Close", "b": "Close", "a": "Close"}
        self.assertEqual(self.audit(rule_id, english, {"c": "關閉", "b": "關閉", "a": "結束"})[0],
                         {("a", rule_id)})
        self.assertEqual(self.audit(rule_id, english, {"b": "關閉", "a": "結束"})[0],
                         {("b", rule_id)})
        self.assertFalse(self.audit(rule_id, english, dict.fromkeys(english, "關閉"))[0])
        self.assertFalse(self.audit(rule_id, {"a": "Shortcut", "b": "Shortcut"}, {"a": "快速鍵", "b": "捷徑"})[0])
        self.assertEqual(self.audit(rule_id, {"a": "Shortcut", "b": "Shortcut"},
                                    {"a": "新增快速鍵", "b": "移除捷徑"})[0], {("b", rule_id)})

    def test_consistency_exemptions_are_limited_to_listed_keys(self):
        exemptions = checker.read_consistency_exemptions({
            "listed": {"source": "Memory", "target": "記憶體", "reason": "硬體記憶體，不同於 bot 記憶。"},
        })
        english = {"a": "Memory", "listed": "Memory", "unlisted": "Memory"}
        chinese = {"a": "記憶", "listed": "記憶體", "unlisted": "記憶體"}
        findings, _ = checker.audit(english, chinese, self.rules, consistency_exemptions=exemptions)
        self.assertEqual(findings, {("unlisted", "consistency")})

    def test_consistency_exemptions_do_not_influence_majority(self):
        exemptions = checker.read_consistency_exemptions({
            "a": {"source": "Memory", "target": "記憶體", "reason": "硬體記憶體。"},
            "b": {"source": "Memory", "target": "記憶體", "reason": "硬體記憶體。"},
        })
        english = {"a": "Memory", "b": "Memory", "c": "Memory", "d": "Memory"}
        chinese = {"a": "記憶體", "b": "記憶體", "c": "記憶", "d": "記憶"}
        findings, _ = checker.audit(english, chinese, self.rules, consistency_exemptions=exemptions)
        self.assertFalse(findings)

    def test_consistency_exemptions_require_exact_source_and_target(self):
        exemptions = checker.read_consistency_exemptions({
            "mem": {"source": "Memory", "target": "記憶體", "reason": "硬體記憶體。"},
        })
        # 原文變更時例外失效
        findings, _ = checker.audit(
            {"a": "Memories", "mem": "Memories"},
            {"a": "記憶", "mem": "記憶體"},
            self.rules,
            consistency_exemptions=exemptions,
        )
        self.assertEqual(findings, {("mem", "consistency")})
        # 譯文變更時例外失效
        findings, _ = checker.audit(
            {"a": "Memory", "mem": "Memory"},
            {"a": "記憶", "mem": "內存空間"},
            self.rules,
            consistency_exemptions=exemptions,
        )
        self.assertEqual(findings, {("mem", "consistency"), ("mem", "mainland:內存")})

    def test_consistency_exemptions_still_enforce_other_rules(self):
        exemptions = checker.read_consistency_exemptions({
            "mem": {"source": "Memory", "target": "內存", "reason": "測試用。"},
        })
        findings, _ = checker.audit(
            {"a": "Memory", "mem": "Memory"},
            {"a": "記憶", "mem": "內存"},
            self.rules,
            consistency_exemptions=exemptions,
        )
        self.assertEqual(findings, {("mem", "mainland:內存")})
        findings, _ = checker.audit(
            {"mem": "Memory"},
            {},
            self.rules,
            consistency_exemptions=exemptions,
        )
        self.assertEqual(findings, {("mem", "missing")})

    def test_invalid_consistency_exemptions_are_rejected(self):
        for malformed in (
            [],
            {"a": "bad"},
            {"a": {"source": "", "target": "記憶體", "reason": "理由"}},
            {"a": {"source": "Memory", "target": " ", "reason": "理由"}},
            {"a": {"source": "Memory", "target": "記憶體", "reason": ""}},
            {"a": {"source": "Memory", "target": "記憶體"}},
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                checker.read_consistency_exemptions(malformed)

    def test_consistency_exemptions_file_is_valid(self):
        exemptions = checker.read_consistency_exemptions(checker.read_json(checker.CONSISTENCY_EXEMPTIONS))
        self.assertIsInstance(exemptions, dict)


class TranslationBaselineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = checker.load_rules()

    def report(self, findings, baseline, previous=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = checker.report(findings, baseline, previous, self.rules, {}, 2)
        return code, output.getvalue()

    def test_new_error_or_stale_baseline_entry_fails(self):
        old = {("old", "untranslated")}
        new = {("new", "untranslated")}
        self.assertEqual(self.report(old, old)[0], 0)
        code, output = self.report(new, old)
        self.assertEqual(code, 1)
        self.assertIn("請移除基準", output)
        self.assertIn("請補上繁體中文譯文", output)
        self.assertEqual(self.report(set(), set(), previous=old)[0], 0)

    def test_adding_to_baseline_fails_even_when_finding_is_suppressed(self):
        new = {("new", "untranslated")}
        self.assertEqual(self.report(new, new, previous=set())[0], 1)

    def test_warning_has_details_without_failing(self):
        warning = {("item", "mainland:點擊")}
        code, output = self.report(warning, set())
        self.assertEqual(code, 0)
        self.assertIn("警告（新增）\titem\tmainland:點擊", output)

    def test_invalid_baseline_is_rejected(self):
        for malformed in ([], {"a": "untranslated"}, {"a": []}, {"a": ["untranslated", "untranslated"]}):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                checker.read_baseline(malformed)

    def test_reads_baseline_from_comparison_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline = root / "baseline.json"

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                     "-c", "commit.gpgsign=false", *args],
                    cwd=root, encoding="utf-8", stderr=subprocess.PIPE,
                ).strip()

            git("init", "-q")
            git("commit", "-qm", "Initial", "--allow-empty")
            initial = git("rev-parse", "HEAD")
            baseline.write_text('{"old": ["untranslated"]}', encoding="utf-8")
            git("add", baseline.name)
            git("commit", "-qm", "Baseline")
            baseline.write_text('{"new": ["untranslated"]}', encoding="utf-8")
            with patch.object(checker, "ROOT", root), patch.object(checker, "BASELINE", baseline):
                self.assertIsNone(checker.baseline_at(initial))
                self.assertEqual(checker.baseline_at("HEAD"), {("old", "untranslated")})
