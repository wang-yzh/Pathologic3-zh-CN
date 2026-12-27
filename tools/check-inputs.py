"""Check translated button prompts against the player's Steam Build 26404273.

Read-only. This checks the default action map, not a player's overrides, glyphs
or whether a particular notification actually appears. No game data is exported.
"""
import argparse
import hashlib
import mmap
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
        self.ids = {}
        for _ in range(10):
            group = self.text()
            self.text()  # map ID
            self.pos += 12  # asset reference
            for _ in range(self.integer()):
                key = group + '/' + self.text()
                self.integer()  # action type
                self.text()  # control type
                self.ids[key] = self.text()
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


def check_saves(actions, interactions):
    # Profile deletion and single-save deletion are different commands.
    rows = {
        'UI/ProfileStart': ('space', 'buttonSouth'),
        'UI/ProfileDelete': ('delete', 'buttonNorth'),
        'UI/ConfirmDialog': ('space', 'buttonWest'),
        'UI/Cancel': ('escape', 'buttonEast'),
        'UI/RemoveSave': ('', 'buttonNorth'),
        'UI/SelectSaveHint': ('<Mouse>/leftButton',),
        'UI/Submit': ('enter', 'buttonSouth'),
        'Photomode/Cells': ('c', 'buttonNorth'),
        'Photomode/PrintScreen': ('p', 'buttonWest'),
        'Photomode/BigPrintScreen': ('b', 'select', 'touchpadButton'),
        'Photomode/HideUI': ('h', 'rightStickPress'),
        'Photomode/Save': ('f5',),
        'Photomode/Load': ('f8',),
        'Photomode/Reset': ('f2',),
    }
    for key, (desktop, *buttons) in rows.items():
        expected = {'<Gamepad>/' + b: 'Press(behavior=1)' if b == 'buttonSouth' else '' for b in buttons}
        if desktop:
            expected[desktop if desktop.startswith('<') else '<Keyboard>/' + desktop] = ''
        if actions.get(key) != set(expected) or any(interactions.get((key, k)) != v for k, v in expected.items()):
            raise ValueError('Profile, save or photo binding mismatch: ' + key)
    return len(rows)


def check_bags(actions, interactions):
    # The world and the exchange panel use different actions on the same keys.
    rows = {
        'Interact/DefaultInteract': ('e', 'buttonWest', 'Press(behavior=1)', 'Press(behavior=1)'),
        'Interact/SecondInteract': ('e', 'buttonWest', 'Hold', 'Hold'),
        'Inventory/Trade': ('e', 'buttonWest', 'Hold', ''),
        'UI/ContextMenu': ('<Mouse>/rightButton', 'buttonNorth', '', ''),
        'UI/TakeAll': ('f', 'buttonWest', '', ''),
        'Inventory/UseSelectedSlot': ('f', 'buttonSouth', 'Press(behavior=1)', 'Press(behavior=1)'),
        'Inventory/UseInventoryItem': ('', 'buttonWest', '', ''),
        'Inventory/Tooltip': ('', 'rightStickPress', '', ''),
        'Inventory/ItemDividerLeft': ('', 'dpad/left', '', ''),
        'Inventory/ItemDividerRight': ('', 'dpad/right', '', ''),
        'Inventory/LootHint': ('<Mouse>/leftButton', 'buttonSouth', '', ''),
        'Inventory/NextSlot': ('<Mouse>/scroll/up', 'dpad/right', '', ''),
        'Inventory/PrevSlot': ('<Mouse>/scroll/down', 'dpad/left', '', ''),
    }
    for index, button in enumerate('zxcv', 1):
        rows['Inventory/FastSlot' + str(index)] = (button, '', '', '')
    for key, (desktop, pad, desktop_mode, pad_mode) in rows.items():
        expected = {}
        if desktop:
            expected[desktop if desktop.startswith('<') else '<Keyboard>/' + desktop] = desktop_mode
        if pad:
            expected['<Gamepad>/' + pad] = pad_mode
        if actions.get(key) != set(expected) or any(interactions.get((key, k)) != v for k, v in expected.items()):
            raise ValueError('Unexpected inventory binding or interaction: ' + key)
    return len(rows)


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


# Build-specific Unity object IDs and offsets. Never use on unrecognized files.
RESOURCES = 'fffa73427dafec3c96bd9e31b380985c88ca3e2390b826740d52016a72e0712f'
ORIGINAL = '11228b43404d583b20830f81beb0f43e9c5ad40b4803038a9c4e939ca4f55d40'
PATCHED = '048725f1af655f1c6f952272174f40bbbc81ba5caee7d56273fb6a9ad0dba6c0'


def check_installed_ui(raw, header, labels, used):
    original, target = header.split('\t')
    digest = hashlib.sha256(raw).hexdigest()
    if digest == original:
        print('Original English.txt: checked proposed translations only')
        return False
    if digest != target:
        raise ValueError('English.txt does not match the original or this translation version')
    installed = {}
    for row in raw.decode('utf-8-sig').split('\r\n'):
        if not row:
            continue
        key, space, value = row.partition(' ')
        if not space or not key.startswith('{') or not key.endswith('}') or key[1:-1] in installed:
            raise ValueError('Unexpected localization record')
        installed[key[1:-1]] = value
    for key in sorted(used):
        if not labels.get(key) or installed.get(key) != labels[key]:
            raise ValueError('Installed UI translation mismatch: ' + key)
    print('Installed controls and button labels matched:', len(used))
    return True


def check_ui(data, ids, labels, header):
    with (data / 'resources.assets').open('rb') as resources, (data / 'sharedassets0.assets').open('rb') as shared:
        with mmap.mmap(resources.fileno(), 0, access=mmap.ACCESS_READ) as res, \
                mmap.mmap(shared.fileno(), 0, access=mmap.ACCESS_READ) as fonts:
            digest = hashlib.sha256(fonts).hexdigest()
            if hashlib.sha256(res).hexdigest() != RESOURCES or digest not in (ORIGINAL, PATCHED):
                raise ValueError('Expected Steam 26404273 UI assets and original or matching font patch')
            used = audit_ui(res, fonts, digest == PATCHED, ids, labels)
    raw = (data / 'StreamingAssets/Localizations/English.txt').read_bytes()
    installed = check_installed_ui(raw, header, labels, used)
    if installed != (digest == PATCHED):
        raise ValueError('English.txt and font patch are in different states')


def audit_ui(res, fonts, patched, ids, labels):
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def asset(pid, file_id=0):
        buf, table = {0: (res, 34052), 3: (fonts, 2180)}[file_id]
        obj, offset, size = struct.unpack_from('<QQI', buf, table + pid * 24)
        start = struct.unpack_from('>Q', buf, 32)[0] + offset
        require(obj == pid and start + size <= len(buf), 'Invalid object')
        return buf[start:start + size]

    def pointer(buf, offset):
        return struct.unpack_from('<iq', buf, offset)

    def string(buf, pos):
        size, = struct.unpack_from('<I', buf, pos)
        stop = pos + 4 + size
        require(stop <= len(buf), 'Invalid UI string')
        return buf[pos + 4:stop].decode('utf-8'), (stop + 3) & ~3

    def action(buf, pos):
        file_id, pid = pointer(buf, pos)
        record = asset(pid, file_id)
        name, end = string(record, 28)
        require(pointer(record, 16) == (1, 9999) and ids.get(name) == string(record, end + 12)[0],
                'Action ID mismatch: ' + name)
        return name

    used = set()

    def label(key):
        used.add(key)
        require(re.search('[一-龥]', labels.get(key, '')), 'Missing Chinese UI label: ' + key)

    def check_font(buf, pos):
        file_id, pid = pointer(buf, pos)
        text = asset(pid)
        _, end = string(text, 88)
        require(file_id == 0 and pointer(text, 16) == (1, 9709) and pointer(text, end + 4) == (3, 930),
                'Unexpected button font')

    for key in labels:
        if key.startswith('UI.ControlsInfo.'):
            label(key)
    require(len(used) == 63, 'Unexpected control label count')
    settings = asset(230521)
    require(string(settings, 28)[0] == 'InputActionsSettings', 'Wrong settings object')
    pos = 100
    rebind = {}
    for count in (23, 16):
        require(struct.unpack_from('<I', settings, pos)[0] == count, 'Wrong rebind list size')
        pos += 4
        for _ in range(count):
            key, pos = string(settings, pos)
            require(key.startswith('{UI.ControlsInfo.') and key.endswith('}'), 'Wrong action key')
            key = key[1:-1]
            label(key)
            name = action(settings, pos)
            require(rebind.setdefault(key, name) == name, 'Rebind action disagreement: ' + key)
            pos += 20
    require(len(rebind) == 24, 'Wrong number of distinct settings labels')
    require(pointer(asset(238018), 52) == (0, 244632), 'Unexpected rebind template')
    template = asset(244632)
    for pos in (64, 76, 112):  # action, key icon, rebind overlay
        check_font(template, pos)
    fallback = 934 if patched else 933
    require(pointer(asset(930, 3), 460) == (0, fallback), 'Unexpected Chianti fallback')
    require(string(asset(934, 3), 28)[0] == 'NotoSansSC-Regular SDF', 'SC font not found')

    # Empty descriptions normally use the action suffix. Seven buttons have
    # a separate state controller, so verify both sides of each toggle instead.
    toggles = {
        'Inventory/Tooltip': ('UI.Menu.BottomButtons.Tooltip', 'On', 'Off'),
        'UI/InspectionTagsMode': ('UI.ControlsInfo.InspectionTagsMode', 'On', 'Off'),
        'UI/UINavigationScrollMode': ('UI.ControlsInfo.ScrollCursorMode', 'On', 'Off'),
    }
    counts = Counter()
    tooltip_targets = set()
    tooltip_buttons = set()
    photo_bars = set()
    photo_buttons = set()
    photo_names = ('Cells', 'PrintScreen', 'BigPrintScreen', 'HideUI', 'Save', 'Load', 'Reset')
    for pid in range(229307, 260099):
        buf = asset(pid)
        if pointer(buf, 16) == (1, 9329):
            photo_bars.add(pointer(buf, 0))
            for index, suffix in enumerate(photo_names):
                file_id, target = pointer(buf, 32 + 12 * index)
                button = asset(target, file_id)
                require(file_id == 0 and pointer(button, 16) == (1, 7868) and string(button, 36)[0] == ''
                        and action(button, 40) == 'Photomode/' + suffix, 'Photo button mismatch: ' + suffix)
                photo_buttons.add(target)
        if pointer(buf, 16) == (1, 6220):
            tooltip_targets.add(pointer(buf, 32))
        if pointer(buf, 16) != (1, 7868):
            continue
        description, pos = string(buf, 36)
        name = action(buf, pos)
        check_font(buf, pos + 12)
        if description:
            require(description.startswith('{') and description.endswith('}'), 'Bad control key')
            label(description[1:-1])
            counts['explicit'] += 1
        elif name in toggles:
            prefix, on, off = toggles[name]
            label(prefix + on)
            label(prefix + off)
            counts[name] += 1
            if name == 'Inventory/Tooltip':
                tooltip_buttons.add((0, pid))
        else:
            label('UI.Menu.BottomButtons.' + name.split('/')[-1])
            counts['derived'] += 1
    require(len(photo_bars) == 7 and len(photo_buttons) == 49, 'Unexpected photo control count')
    print('Photo bars: 7, buttons: 49 (included in context buttons)')
    require(action(asset(232178), 64) == 'UI/ConfirmDialog', 'Profile confirmation mismatch')
    for offset, suffix in [(100, 'ProfileStart'), (112, 'ProfileDelete')]:
        file_id, target = pointer(asset(232178), offset)
        require(action(asset(target, file_id), 40) == 'UI/' + suffix, 'Profile button mismatch: ' + suffix)
    for pid, suffix in [(241787, 'RemoveSave'), (242449, 'Submit'), (252083, 'SelectSaveHint')]:
        require(action(asset(pid), 68) == 'UI/' + suffix, 'Save button mismatch: ' + suffix)
    require(pointer(asset(241787), 108) == (0, 240073) and b'OnDeleteClick' in asset(241787),
            'Unexpected save deletion handler')
    require(tooltip_buttons == tooltip_targets and len(tooltip_targets) == 5,
            'Tooltip control mismatch')
    require(pointer(asset(244088), 56) == (0, 240872) and pointer(asset(257988), 104) == (0, 257583),
            'Mode toggle control mismatch')
    require(counts == {'explicit': 46, 'derived': 155, 'Inventory/Tooltip': 5,
                       'UI/InspectionTagsMode': 1, 'UI/UINavigationScrollMode': 1}, 'Unexpected button coverage')
    print('Rebind rows: 23 keyboard/mouse, 16 gamepad; 24 distinct labels')
    print('Context buttons: 46 explicit, 155 by action, 7 toggles; Chianti fallback:',
          'Noto Sans SC' if patched else 'original (not patched)')
    require(len(used) == 98, 'Unexpected number of distinct controls and button labels')
    for pid, suffix, font in [(238889, 'DeleteButton', 931), (247411, 'NotDeleteButton', 931),
                              (248157, 'DeleteDescription', 930), (255224, 'DeleteProfile', 937)]:
        key = 'UI.Menu.Profiles.' + suffix
        buf = asset(pid)
        text, end = string(buf, 32)
        file_id, target = pointer(buf, end + 16)
        tmp = asset(target, file_id)
        _, end = string(tmp, 88)
        require(text == '{' + key + '}' and pointer(tmp, 16) == (1, 9709)
                and pointer(tmp, end + 4) == (3, font), 'Profile dialog mismatch: ' + key)
        if patched:
            offset = {930: 460, 931: 456, 937: 536}[font]
            require(pointer(asset(font, 3), offset) == (0, 934), 'Profile dialog font fallback mismatch')
        label(key)
    require(len(used) == 102, 'Unexpected profile dialog coverage')
    return used


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    parser.add_argument('--ui', action='store_true', help='also inspect the controls list, context buttons and font links')
    args = parser.parse_args()
    table = Path(__file__).resolve().parents[1] / 'translations' / 'English.tsv'
    header, *rows = table.read_text(encoding='utf-8').splitlines()
    labels = dict(row.split('\t') for row in rows)
    if len(labels) != len(rows):
        raise ValueError('Duplicate label')
    mapping = InputMap(args.game)
    actions = mapping.read()
    if args.ui:
        check_ui(args.game / 'Pathologic3_Data', mapping.ids, labels, header)
    print('Profile, save and photo actions checked:', check_saves(actions, mapping.interactions))
    check_casebook(actions, mapping.interactions)
    print('Inventory and barter bindings checked:', check_bags(actions, mapping.interactions))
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
