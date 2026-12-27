import hashlib
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('inputs', Path(__file__).with_name('check-inputs.py'))
inputs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inputs)


class UIAuditTests(unittest.TestCase):
    key = 'UI.ControlsInfo.Inventory'
    raw = ('{' + key + '} 背包\r\n').encode('utf-8-sig')

    def check(self, raw, translation='背包'):
        header = 'unused\t' + hashlib.sha256(raw).hexdigest()
        return inputs.check_installed_ui(raw, header, {self.key: translation}, {self.key})

    def test_match(self):
        self.assertTrue(self.check(self.raw))

    def test_original(self):
        header = hashlib.sha256(self.raw).hexdigest() + '\tnew'
        self.assertFalse(inputs.check_installed_ui(self.raw, header, {}, {self.key}))

    def test_wrong_translation(self):
        with self.assertRaisesRegex(ValueError, 'translation mismatch'):
            self.check(self.raw, '衣袋')

    def test_bad_record(self):
        for data in (self.raw * 2, b'bad record', b'{missing space}'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.check(data)

    def test_missing_key(self):
        with self.assertRaisesRegex(ValueError, 'translation mismatch'):
            self.check(b'{UI.Other} Text\r\n')

    def test_unknown_file(self):
        with self.assertRaisesRegex(ValueError, 'English.txt'):
            inputs.check_installed_ui(self.raw, 'old\tnew', {}, set())


if __name__ == '__main__':
    unittest.main()
