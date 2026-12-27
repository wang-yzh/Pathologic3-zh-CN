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


class RebindTests(unittest.TestCase):
    def setUp(self):
        self.rows = {}
        for suffix, name, desktop, pad in inputs.REBIND:
            records = self.rows.setdefault(name, [])
            if name == 'Movement/Move':
                if not records:
                    records.append(('2D Vector', '2DVector', '', 4, ''))
                records.append((suffix[4:].lower(), '<Keyboard>/' + desktop, '', 8, ''))
                continue
            if pad:
                group = 'Gamepad_Xbox;Gamepad_PlayStation' if name != 'UI/Mind' else 'Gamepad_Xbox'
                records.append(('', '<Gamepad>/' + pad, group, 0, ''))
                if name == 'UI/Mind':
                    records.append(('', '<Gamepad>/touchpadButton', 'Gamepad_PlayStation', 0, ''))
            if desktop.startswith('<Mouse>/scroll/'):
                part = 'negative' if desktop.endswith('/down') else 'positive'
                records.extend([('1D Axis', '1DAxis', '', 4, ''), (part, desktop, '', 8, '')])
            elif desktop:
                path = desktop if desktop.startswith('<') else '<Keyboard>/' + desktop
                records.append(('', path, '', 0, ''))
        self.rows['Weapon/Aim'] = [('', path, '', 0, '') for path in ('<Mouse>/rightButton', '<Gamepad>/leftTrigger')]
        self.rows['UI/WeaponSelectorNavigation'] = [('', '<Gamepad>/rightStick', 'Gamepad_Xbox;Gamepad_PlayStation', 0, '')]

    def test_defaults(self):
        self.assertEqual(inputs.check_rebind_defaults(self.rows), 55)

    def test_swapped_parts(self):
        records = self.rows['Movement/Move']
        records[1], records[2] = records[2], records[1]
        with self.assertRaisesRegex(ValueError, 'MoveUp'):
            inputs.check_rebind_defaults(self.rows)

    def test_wrong_scheme(self):
        self.rows['UI/Mind'][1] = ('', '<Gamepad>/touchpadButton', 'Gamepad_Xbox', 0, '')
        with self.assertRaisesRegex(ValueError, 'PlayStation default: Mindmap'):
            inputs.check_rebind_defaults(self.rows)

    def test_scroll_sign(self):
        self.rows['Inventory/NextSlot'][-1] = ('negative', '<Mouse>/scroll/up', '', 8, '')
        with self.assertRaisesRegex(ValueError, 'NextItem'):
            inputs.check_rebind_defaults(self.rows)

    def test_wheel_stick(self):
        self.rows['UI/WeaponSelectorNavigation'] = [('', '<Gamepad>/leftStick', '', 0, '')]
        with self.assertRaisesRegex(ValueError, 'WeaponSelectorNavigation'):
            inputs.check_rebind_defaults(self.rows)


if __name__ == '__main__':
    unittest.main()
