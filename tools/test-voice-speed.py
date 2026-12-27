"""Run with Python; uses synthetic data only, no game installation needed."""
import importlib.util
import math
from pathlib import Path
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('speed', Path(__file__).with_name('check-voice-speed.py'))
speed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(speed)


class VoiceSpeedTests(unittest.TestCase):
    def test_only_last_segment(self):
        self.assertEqual(speed.density('前文<split=2><split=3><b>尾：</b>甲A', 3.5), 7)
        self.assertTrue(math.isinf(speed.density('前文<split=2>尾', 2)))
        self.assertTrue(math.isinf(speed.density('前文<split=2>尾', 1)))

    def test_width(self):
        self.assertEqual(speed.density('甲乙。', .375), 8)
        self.assertGreater(speed.density('甲乙。', .37), 8)
        self.assertEqual(speed.density('A…', 1), 1.5)

    def test_dotted_take(self):
        key = 'Voiceover.Russian.Characters.Example.All.123.1.Name'
        paths = {key.casefold(): ('123.1', 450)}
        clips = {'123.1': 1.02, '1': 1, '123': 1}
        self.assertEqual(speed.match(key, paths, clips), ('123.1', 1.02))
        self.assertIsNone(speed.match(key, paths, {'1': 1, '123': 1}))
        self.assertIsNone(speed.match(key, paths, {'123.1': 1.2}))
        self.assertIsNone(speed.match(key, {key.casefold(): ('123', 450)}, clips))
        self.assertIsNone(speed.match(key, {key.casefold(): ('123.1', 451)}, clips))
        self.assertIsNone(speed.match(key, {}, clips))

    def test_player_takes(self):
        dotted = 'Voiceover.Russian.Player.Suicide.Suicide_1.1.Name'
        mind = 'Voiceover.Russian.Player.Mind_Reactions.Scene.RU_003-2.Name'
        clips = {'1': 6, 'suicide_1.1': 1.2, 'ru_003-2': .8}
        keys = [mind, dotted, mind.replace('Russian', 'English')]
        self.assertEqual(speed.player_durations('Russian', keys, clips), {mind: .8, dotted: 1.2})
        with self.assertRaises(ValueError):
            speed.player_durations('Russian', [dotted], {'1': 6, 'suicide_1': 2})
        with self.assertRaises(ValueError):
            speed.player_durations('Russian', keys + ['Voiceover.Russian.Characters.X.ru_003-2.Name'], clips)
        with self.assertRaises(ValueError):
            speed.player_durations('Russian', [mind.replace('Mind_Reactions', 'Other')], clips)

    def test_reject_unknown_file_without_changing_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'globalgamemanagers'
            path.write_bytes(b'example')
            with self.assertRaises(ValueError):
                speed.annotations(Path(folder))
            self.assertEqual(path.read_bytes(), b'example')


if __name__ == '__main__':
    unittest.main()
