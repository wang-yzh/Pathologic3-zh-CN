"""Check translated button prompts against the player's Steam Build 26404273.

Read-only. This checks the default action map, not a player's overrides, glyphs
or whether a particular notification actually appears. No game data is exported.
"""
import argparse
import hashlib
import re
import struct
from collections import Counter
from pathlib import Path


class InputMap:
    """Read the pinned GameInputActions object only, without running the game."""
    def __init__(self, game):
        file = game / 'Pathologic3_Data' / 'globalgamemanagers.assets'
        with file.open('rb') as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
            if digest.hexdigest() != '0b177c0123794dae748dea18e399b6975896ed574b2b1c167598ca34a6893920':
                raise ValueError('Expected unmodified globalgamemanagers.assets, Steam 26404273')
            stream.seek(30704720)
            self.data = stream.read(40636)
        self.pos = 28
        if self.text() != 'GameInputActions' or self.integer() != 10:
            raise ValueError('Unexpected input asset')

    def integer(self):
        result, = struct.unpack_from('<I', self.data, self.pos)
        self.pos += 4
        return result

    def text(self):
        size = self.integer()
        start = self.pos
        self.pos += (size + 3) & ~3
        return self.data[start:start + size].decode('utf-8')

    def read(self):
        actions = {}
        for _ in range(10):
            group = self.text()
            self.text()  # map ID
            self.pos += 12  # asset reference
            for _ in range(self.integer()):
                key = group + '/' + self.text()
                self.integer()  # action type
                self.text()  # control type
                self.text()  # ID
                self.text()  # processors
                self.text()  # interactions
                if self.integer() != 0 or key in actions:
                    raise ValueError('Unexpected action layout: ' + key)
                self.integer()  # flags
                actions[key] = set()
            for _ in range(self.integer()):
                self.text()  # composite part
                self.text()  # ID
                path = self.text()
                self.text()  # interactions
                self.text()  # processors
                self.text()  # control schemes
                key = group + '/' + self.text()
                self.integer()  # flags
                if path.startswith('<'):
                    actions[key].add(path)
        if len(actions) != 129 or self.integer() != 3:  # scheme count
            raise ValueError('Unexpected input map size')
        return actions


def audit(actions, labels):
    counts = Counter()
    gamepad = 0
    for key, label in labels.items():
        for action in re.findall(r'<InputActions/([^>]+)>', label):
            if action not in actions:
                raise ValueError('Undefined action: ' + key + ' -> ' + action)
            if 'Gamepad' in key:
                if not any(path.startswith('<Gamepad>/') for path in actions[action]):
                    raise ValueError('No gamepad binding: ' + key + ' -> ' + action)
                gamepad += 1
            counts[action] += 1
    no_default = {action: n for action, n in counts.items() if not actions[action]}
    if sum(counts.values()) != 124 or no_default != {'Weapon/Visor': 3}:
        raise ValueError('Unexpected action count or unbound prompts: ' + str(no_default))
    return len(counts), sum(counts.values()), gamepad, no_default


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    args = parser.parse_args()
    table = Path(__file__).resolve().parents[1] / 'translations' / 'English.tsv'
    rows = table.read_text(encoding='utf-8').splitlines()[1:]
    labels = dict(row.split('\t') for row in rows)
    if len(labels) != len(rows):
        raise ValueError('Duplicate label')
    actions = InputMap(args.game).read()
    unique, total, gamepad, no_default = audit(actions, labels)
    print('Defined action references:', total, 'distinct:', unique)
    print('References in gamepad-specific hints with a gamepad binding:', gamepad)
    print('Defined but no default button (reference counts):', no_default)


if __name__ == '__main__':
    main()
