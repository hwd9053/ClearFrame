"""Check message templates and preferences without requiring a GPU or GUI."""
import ast
import tempfile
import unittest
from pathlib import Path
from string import Formatter
from unittest.mock import patch, Mock

import i18n
from clocktext import clock, time_range

ROOT = Path(__file__).resolve().parents[1]


class LanguageTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.language())

    def test_windows_display_language(self):
        with patch.object(i18n.ctypes, 'windll', create=True) as win:
            for lang_id, code in [(0x0804, 'zh'), (0x0404, 'zh'), (0x0C04, 'zh'),
                                  (0x0409, 'en'), (0x0411, 'en')]:
                win.kernel32.GetUserDefaultUILanguage.return_value = lang_id
                self.assertEqual(i18n.system_language(), code)

    def test_save_and_fallback(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(i18n, 'system_language', return_value='en'):
            path = Path(folder) / 'language.json'
            with patch.object(i18n, 'PREFERENCE', path):
                self.assertEqual(i18n.saved_language(), 'en')
                for value in ('zh', 'en', 'zh'):
                    i18n.set_language(value)
                    i18n.save_language()
                    self.assertEqual(i18n.saved_language(), value)
                for invalid in ('{', '"fr"', '[]'):
                    path.write_text(invalid, encoding='utf-8')
                    self.assertEqual(i18n.saved_language(), 'en')

    def test_templates(self):
        def fields(s):
            return sorted((key, fmt, conversion) for _, key, fmt, conversion
                          in Formatter().parse(s) if key is not None)

        for source, english in i18n.ENGLISH.items():
            with self.subTest(source=source):
                self.assertTrue(english.strip())
                self.assertNotRegex(english, '[一-龥]')
                self.assertEqual(fields(source), fields(english))
        for module in ('ClearFrame', 'engine', 'preview', 'preview_worker', 'mkv_display', 'clocktext'):
            tree = ast.parse((ROOT / (module + '.py')).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or getattr(node.func, 'id', '') != 'tr':
                    continue
                arg = node.args[0]
                if isinstance(arg, ast.Constant):
                    with self.subTest(module=module, line=node.lineno):
                        self.assertIn(arg.value, i18n.ENGLISH)
                        self.assertEqual({int(k) for k, _, _ in fields(arg.value)}, set(range(len(node.args)-1)))

    def test_dynamic_text_and_times(self):
        for code, end, error, sample in [('zh', '片尾', '结束时间', '样片02'), ('en', 'End', 'End time', 'Sample 02')]:
            i18n.set_language(code)
            self.assertEqual(clock(None), end)
            self.assertEqual(time_range('1：30', ''), (90, None))
            with self.assertRaisesRegex(ValueError, error):
                time_range('10', '5')
            self.assertEqual(i18n.tr('{0} - 样片{1:02}', '旅行{0}', 2), '旅行{0} - ' + sample)

    def test_job_accounting_is_independent_of_translated_text(self):
        from ClearFrame import Window
        for code in i18n.CODES:
            i18n.set_language(code)
            app = Mock()
            app.compress.get.return_value = False
            app.table.insert.side_effect = ('r1', 'r2', 'r3')
            app.rows = {}
            app.total = 3
            app.count = app.complete = app.skip = app.fail = 0
            app.pb = {}
            app.trial = True
            for outcome in ('checked', 'skipped', 'failed'):
                Window.event(app, dict(file='旅行.mp4', cut_range='00:01 → 00:02'))
                Window.event(app, dict(state='...', done=True, outcome=outcome))
            self.assertEqual((app.complete, app.skip, app.fail), (1, 1, 1))


class WindowTests(unittest.TestCase):
    def test_switch_keeps_settings_and_inputs(self):
        import tkinter as tk
        from ClearFrame import Window
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        self.addCleanup(i18n.set_language, i18n.language())
        with patch('ClearFrame.threading.Thread'), patch.object(i18n, 'saved_language', return_value='zh'), \
                patch.object(i18n, 'save_language'):
            app = Window(root)
            app.event(dict(backend='python.exe', ff='ffmpeg.exe', gpu='av1_nvenc'))
            app.add([Path(__file__)])
            app.trim.set(True)
            app.mode_changed()
            app.segments = [('01:00', '03:00'), ('06:00', '09:00')]
            app.begin.set('01:00')
            app.until.set('03:00')
            app.join = False
            app.snap.current(1)
            app.metric.current(1)
            app.metric_change()
            app.quality.current(3)
            app.out.set('D:/视频/Output')
            for index, title in [(0, 'Trim & compress'), (1, '剪辑并压缩')]:
                app.languages.current(index)
                app.change_language()
                self.assertEqual(app.go.cget('text'), title)
                self.assertEqual(app.snap.current(), 1)
                self.assertEqual(app.quality.get(), '97')
                self.assertEqual(app.metric.get(), 'VMAF')
                self.assertEqual(app.codec.current(), 2)
                self.assertEqual(app.out.get(), 'D:/视频/Output')
                self.assertEqual(len(app.table.get_children()), 1)
                self.assertEqual(app.segments[1], ('06:00', '09:00'))
                self.assertFalse(app.join)
                self.assertEqual((app.begin.get(), app.until.get()), app.segments[0])
            app.metric.current(2)
            app.review.current(0)
            app.metric_change()
            self.assertEqual(app.review.current(), 1)
            self.assertEqual(app.quality.get(), '96')
            app.languages.current(0)
            app.change_language()
            self.assertEqual(app.metric.get(), 'Smart')
            self.assertEqual(app.quality.get(), '96')
            app.lock(True)
            self.assertEqual(str(app.languages.cget('state')), 'disabled')

    def test_compact_layout_and_controls_after_stop(self):
        import tkinter as tk
        from ClearFrame import Window
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        self.addCleanup(i18n.set_language, i18n.language())
        with patch('ClearFrame.threading.Thread'), patch.object(i18n, 'saved_language', return_value='en'), \
                patch.object(i18n, 'save_language'):
            app = Window(root)
            app.event(dict(backend='python.exe', ff=None, gpu='av1_nvenc'))
            root.geometry('960x650')
            # Windows needs the native map and resize events before checking child visibility.
            root.update()
            self.assertTrue(app.encoderbar.winfo_ismapped())
            self.assertFalse(app.options.winfo_ismapped())
            app.more.invoke()
            app.conflict.current(1)
            app.naming.current(2)
            app.trim.set(True)
            app.compress.set(False)
            app.mode_changed()
            root.update()
            self.assertTrue(app.conflict.winfo_ismapped())
            self.assertFalse(app.encoderbar.winfo_ismapped())
            self.assertFalse(app.naming.winfo_ismapped())
            self.assertGreaterEqual(app.view_button.winfo_width(), app.view_button.winfo_reqwidth())
            app.languages.current(1)
            app.change_language()
            app.compress.set(True)
            app.mode_changed()
            root.update()
            self.assertTrue(app.options.winfo_ismapped())
            self.assertEqual(app.conflict.current(), 1)
            self.assertEqual(app.naming.current(), 2)
            self.assertGreater(app.table.winfo_height(), 45)
            app.cancel = Mock()
            for _ in range(2):
                app.lock(True)
                self.assertTrue(app.stopbutton.instate(['!disabled']))
                self.assertTrue(app.more.instate(['disabled']))
                app.stopbutton.invoke()
                self.assertTrue(app.stopbutton.instate(['disabled']))
                app.lock(False)
                self.assertFalse(app.stopbutton.winfo_manager())
            self.assertEqual(app.cancel.touch.call_count, 2)
