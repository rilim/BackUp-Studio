"""File type detection, smooth scalable icons, bounded image reuse and checkbox hit testing."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import file_icons
from file_icons import file_type, icon_rgba, png_bytes, FileIcons, COLORS, TYPE_COLUMN
import ui
import ui_theme
from ui_filelist import checkbox_hit

MARKS = ('☐', '☑', '▣', '—')


class IconTests(unittest.TestCase):
    def test_literal_unicode_windows_and_posix_paths_and_case(self):
        for name, expected in [(r'D:\Ilgas [EP]\Ataskaita.PDF', 'pdf'),
                               ('muzika/Žodžiai.FLAC', 'audio'), ('photo.JpEg', 'image'),
                               ('archive.tar.gz', 'archive'), ('budget.xlsx', 'sheet'),
                               ('meeting.docx', 'word'), ('a.pptx', 'slides'),
                               ('video.mkv', 'video'), ('test.py', 'code'),
                               ('readme.md', 'text'), ('setup.exe', 'app'),
                               ('unknown.xyz', 'file'), ('.gitignore', 'file'), ('README', 'file')]:
            with self.subTest(name=name):
                self.assertEqual(file_type(name), expected)
        self.assertEqual(file_type('folder.pdf', 'directory'), 'folder')
        self.assertEqual(file_type('blocked.pdf', 'unknown'), 'file')

    def test_icons_follow_display_scale(self):
        for scale, size in ((1.0, (60, 22)), (1.25, (75, 28)), (1.5, (90, 33)), (2.0, (120, 44))):
            rows = icon_rgba('pdf', '☑', False, scale)
            self.assertEqual((len(rows[0]), len(rows)), size)
            self.assertEqual(rows[0][0][3], 0)  # transparent corner

    def test_edges_are_anti_aliased(self):
        alphas = {pixel[3] for row in icon_rgba('word', '☑', False, 1.25) for pixel in row}
        partial = [value for value in alphas if 0 < value < 255]
        self.assertGreater(len(partial), 10)

    def test_all_types_distinct_and_checkbox_does_not_overwrite_type(self):
        for dark in (False, True):
            signatures = set()
            for category in COLORS:
                frames = [icon_rgba(category, mark, dark, 1.25) for mark in MARKS]
                split = round(TYPE_COLUMN * 1.25)
                type_parts = [tuple(tuple(row[split:]) for row in rows) for rows in frames]
                self.assertEqual(len(set(type_parts)), 1, category)
                checkbox_parts = {tuple(tuple(row[:split]) for row in rows) for rows in frames}
                self.assertEqual(len(checkbox_parts), len(MARKS), category)
                signatures.add(type_parts[0])
            self.assertEqual(len(signatures), len(COLORS))
        self.assertNotEqual(icon_rgba('pdf', '☑', False), icon_rgba('pdf', '☑', True))

    def test_png_encoding_is_valid(self):
        data = png_bytes(icon_rgba('image', '☐', False, 1.0))
        self.assertEqual(data[:8], bytes([137, 80, 78, 71, 13, 10, 26, 10]))
        self.assertIn(b'IHDR', data[:20])
        self.assertTrue(data.endswith(b'IEND' + bytes([174, 66, 96, 130])))

    def test_thousands_of_names_share_images_without_opening_files(self):
        with patch('file_icons.tk.PhotoImage') as photo, patch('builtins.open', side_effect=AssertionError('No I/O')):
            icons = FileIcons(None)
            for index in range(3000):
                icons.get(f'nonexistent/{index}.pdf', 'file', '☐')
            self.assertEqual(photo.call_count, 1)
            icons.get('other.PDF', 'file', '☑')
            icons.get('folder.pdf', 'directory', '☐')
            icons.get('bad.pdf', 'unknown', '—')
            self.assertEqual(photo.call_count, 4)
            self.assertEqual(len(icons.cache), 4)

    def test_icons_load_into_tk(self):
        try:
            root = ui.tk.Tk()
        except ui.tk.TclError as error:
            self.skipTest(f'No GUI display: {error}')
        try:
            image = FileIcons(root, False, 1.5).get('a.docx', 'file', '☑')
            self.assertEqual((image.width(), image.height()), (90, 33))
            self.assertEqual(image.transparency_get(0, 0), True)
        finally:
            root.destroy()

    def test_checkbox_hit_is_separate_from_icon_path_heading_and_horizontal_scroll(self):
        tree = SimpleNamespace(identify_region=lambda x, y: 'tree' if y > 30 else 'heading',
            identify_column=lambda x: '#0' if x < 72 else '#1',
            identify_row=lambda y: 'file' if 30 < y < 68 else '',
            bbox=lambda row, column: (2, 30, 72, 38))
        with patch.object(ui_theme, 'SCALE', 1.0):
            for x, y, expected in [(8, 40, False), (19, 40, True), (45, 40, False), (100, 40, False),
                                    (8, 12, False), (8, 90, False)]:
                self.assertEqual(checkbox_hit(tree, SimpleNamespace(x=x, y=y)), expected)
            tree.bbox = lambda row, column: (-25, 30, 72, 38)
            self.assertTrue(checkbox_hit(tree, SimpleNamespace(x=5, y=40)))
            self.assertFalse(checkbox_hit(tree, SimpleNamespace(x=15, y=40)))
        with patch.object(ui_theme, 'SCALE', 1.5):
            tree.bbox = lambda row, column: (2, 30, 72, 38)
            # At 150 % the checkbox is drawn 1.5 times wider: x=46 is still on it.
            self.assertTrue(checkbox_hit(tree, SimpleNamespace(x=46, y=40)))
            self.assertFalse(checkbox_hit(tree, SimpleNamespace(x=55, y=40)))


if __name__ == '__main__':
    unittest.main()
