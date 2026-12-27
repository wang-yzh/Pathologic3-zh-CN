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
        self.interactions = {}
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
                interaction = self.text()
                self.text()  # processors
                self.text()  # control schemes
                key = group + '/' + self.text()
                self.integer()  # flags
                if path.startswith('<'):
                    actions[key].add(path)
                    self.interactions[key, path] = interaction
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


def check_casebook(actions, interactions):
    # The two legends use the same face button but different interactions.
    # Only the controller's discard binding has a Hold, not the mouse hint.
    expected = {
        'Hints/TabletSelectSymptomHint': ('<Mouse>/leftButton', ''),
        'Hints/TabletDiscardSymptom': ('<Mouse>/rightButton', ''),
        'UI/Submit': ('<Gamepad>/buttonSouth', 'Press(behavior=1)'),
        'UI/DiscardTabletSymptom': ('<Gamepad>/buttonSouth', 'Hold'),
    }
    for key, (path, interaction) in expected.items():
        if path not in actions.get(key, ()) or interactions.get((key, path)) != interaction:
            raise ValueError('Unexpected symptom binding: ' + key)


def check_settings(actions):
    # The four thought prompts are composed dynamically, not in English.txt.
    expected = {
        'UI/SetBindingsToDefault': ('x', 'buttonWest'),
        'UI/Cancel': ('escape', 'buttonEast'),
        'Weapon/Tags': ('q', 'leftShoulder'),
        'Interact/Thought1': ('1', 'buttonEast'),
        'Interact/Thought2': ('2', 'buttonNorth'),
        'Interact/Thought3': ('3', 'buttonWest'),
        'Interact/Thought4': ('4', 'buttonSouth'),
    }
    for key, (keyboard, pad) in expected.items():
        if actions.get(key) != {'<Keyboard>/' + keyboard, '<Gamepad>/' + pad}:
            raise ValueError('Unexpected settings or thought binding: ' + key)
    return len(expected)


def check_conversation(actions):
    # Dialog replies, modal confirmation and tutorial advancement are distinct.
    expected = {
        'UI/GamepadNavigation': {'<Gamepad>/leftStick', '<Gamepad>/dpad'},
        'UI/Submit': {'<Keyboard>/enter', '<Gamepad>/buttonSouth'},
        'UI/ConfirmDialog': {'<Keyboard>/space', '<Gamepad>/buttonWest'},
        'UI/CloseTutorial': {'<Keyboard>/space', '<Gamepad>/buttonSouth'},
        'UI/PrevTutorial': {'<Keyboard>/a', '<Keyboard>/leftArrow', '<Gamepad>/dpad/left'},
        'UI/NextTutorial': {'<Keyboard>/d', '<Keyboard>/rightArrow', '<Gamepad>/dpad/right'},
    }
    for key, paths in expected.items():
        if actions.get(key) != paths:
            raise ValueError('Unexpected dialog or tutorial binding: ' + key)
    return len(expected)


def check_notes(actions):
    # P opens the character list. Opening an available dossier is a separate hint.
    expected = {
        'UI/CharacterScreen': {'<Keyboard>/p'},
        'Inventory/LootHint': {'<Mouse>/leftButton', '<Gamepad>/buttonSouth'},
        'UI/Notes': {'<Keyboard>/l', '<Gamepad>/rightStickPress'},
        'UI/ReadNote': {'<Keyboard>/x', '<Gamepad>/buttonSouth'},
        'UI/SelectorLeft': {'<Keyboard>/z', '<Gamepad>/leftShoulder'},
        'UI/SelectorRIght': {'<Keyboard>/c', '<Gamepad>/rightShoulder'},
    }
    for key, paths in expected.items():
        if actions.get(key) != paths:
            raise ValueError('Unexpected notes or dossier binding: ' + key)
    return len(expected)


def check_headquarters(actions):
    expected = {
        'Interact/DefaultInteract': {'<Keyboard>/e', '<Gamepad>/buttonWest'},
        'UI/OpenStaffCommands': {'<Keyboard>/x', '<Gamepad>/buttonSouth'},
        'UI/RemoveStaffCommand': {'<Keyboard>/z', '<Gamepad>/buttonWest'},
        'UI/StaffCarouselFilters': {'<Gamepad>/dpad/up', '<Gamepad>/dpad/down'},
        'UI/StaffCarousel': {'<Gamepad>/dpad/left', '<Gamepad>/dpad/right'},
    }
    for key, paths in expected.items():
        if actions.get(key) != paths:
            raise ValueError('Unexpected command desk binding: ' + key)
    return len(expected)


def check_travel(actions):
    # The reset hint uses the same gamepad face button as Submit, not the
    # separate action that starts a day or confirms a dialog.
    expected = {
        'Hints/MindQuestResetHint': ('<Mouse>/leftButton', 'buttonSouth'),
        'UI/SelectorLeft': ('z', 'leftShoulder'),
        'UI/SelectorRIght': ('c', 'rightShoulder'),  # spelling in the input map
        'UI/Zoom': ('<Mouse>/scroll', 'rightStick'),
        'UI/UINavigationScrollMode': ('', 'leftStickPress'),
        'UI/MindWindowStartDay': ('space', 'buttonWest'),
        'UI/ConfirmDialog': ('space', 'buttonWest'),
        'UI/TimeSkipMoveLeft': ('a leftArrow', 'dpad/left leftStick/left'),
        'UI/TimeSkipMoveRight': ('d rightArrow', 'dpad/right leftStick/right'),
        'UI/TimeSkip': ('space', 'buttonWest'),
        'Map/AddOrRemovePointHint': ('<Mouse>/leftButton', 'buttonSouth'),
        'Map/RemoveLastPoint': ('backspace', 'rightShoulder'),
        'Map/RemoveAllPoints': ('z', 'buttonNorth'),
        'Map/StartNavigation': ('space', 'buttonWest'),
    }
    for key, (desktop, gamepad) in expected.items():
        paths = {p if p.startswith('<') else '<Keyboard>/' + p for p in desktop.split()}
        paths.update('<Gamepad>/' + p for p in gamepad.split())
        if actions.get(key) != paths:
            raise ValueError('Unexpected travel binding: ' + key)
    return len(expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    args = parser.parse_args()
    table = Path(__file__).resolve().parents[1] / 'translations' / 'English.tsv'
    rows = table.read_text(encoding='utf-8').splitlines()[1:]
    labels = dict(row.split('\t') for row in rows)
    if len(labels) != len(rows):
        raise ValueError('Duplicate label')
    mapping = InputMap(args.game)
    actions = mapping.read()
    check_casebook(actions, mapping.interactions)
    print('Settings and thought bindings checked:', check_settings(actions))
    print('Dialog and tutorial bindings checked:', check_conversation(actions))
    print('Notes and dossier bindings checked:', check_notes(actions))
    print('Command desk bindings checked:', check_headquarters(actions))
    print('Travel bindings checked:', check_travel(actions))
    print('Symptom controls: left/right click; controller press/hold')
    unique, total, gamepad, no_default = audit(actions, labels)
    print('Defined action references:', total, 'distinct:', unique)
    print('References in gamepad-specific hints with a gamepad binding:', gamepad)
    print('Defined but no default button (reference counts):', no_default)


if __name__ == '__main__':
    main()
