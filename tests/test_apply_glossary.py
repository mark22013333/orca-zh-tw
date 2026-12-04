"""新版刪除舊 key 後，術語正規化仍須確實寫回。"""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import apply_glossary as glossary


class ApplyGlossaryTests(unittest.TestCase):
    def test_shortcut_normalization_preserves_protected_text(self):
        self.assertEqual(
            glossary.normalize_shortcut("`快捷鍵` <kbd>鍵盤快捷鍵</kbd>", "Keyboard shortcut"),
            "`快捷鍵` <kbd>快速鍵</kbd>",
        )
        self.assertEqual(glossary.normalize_shortcut("新增快速鍵", "Add shortcut"), "新增快速鍵")
        self.assertEqual(
            glossary.normalize_shortcut("側邊欄快速鍵", "Sidebar shortcut"), "側邊欄捷徑"
        )

    def test_shortcut_rules_require_one_unambiguous_sense(self):
        cases = [
            ("Change the keyboard shortcut.", "變更捷徑。", "變更快速鍵。"),
            ("Press the shortcut in the sidebar.", "按下側邊欄中的快速鍵。", "按下側邊欄中的快速鍵。"),
            ("Press the shortcut in the sidebar.", "按下側邊欄中的快捷鍵。", "按下側邊欄中的快捷鍵。"),
            ("Use the keyboard shortcut or the app shortcut.", "使用快速鍵或應用程式捷徑。", "使用快速鍵或應用程式捷徑。"),
            ("Compare the keyboard shortcut and the shortcut.", "比較快速鍵與捷徑。", "比較快速鍵與捷徑。"),
            ("Press the shortcut from keybindings.json.", "按下捷徑。", "按下捷徑。"),
        ]
        for source, zh, expected in cases:
            with self.subTest(source=source, zh=zh):
                self.assertEqual(glossary.normalize_shortcut(zh, source), expected)

    def test_removed_override_does_not_prevent_normalization(self):
        with tempfile.TemporaryDirectory() as directory:
            en = Path(directory) / 'en.json'
            pack = Path(directory) / 'zh.json'
            en.write_text(json.dumps({'label': 'Agent'}))
            pack.write_text(json.dumps({'label': 'agent'}))
            with patch.object(glossary, 'PACK', pack), \
                 patch.object(glossary, 'OVERRIDES', {'deleted': '已刪除'}), \
                 patch('sys.argv', ['apply_glossary.py', str(en)]), \
                 contextlib.redirect_stdout(io.StringIO()), \
                 contextlib.redirect_stderr(io.StringIO()):
                glossary.main()
            self.assertEqual(json.loads(pack.read_text()), {'label': 'Agent'})
