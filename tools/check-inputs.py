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
        self.bindings = {}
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
                self.bindings[key] = []
            for _ in range(self.integer()):
                part = self.text()  # composite part
                self.text()  # ID
                path = self.text()
                interaction = self.text()
                self.text()  # processors
                schemes = self.text()  # control schemes
                key = group + '/' + self.text()
                flags = self.integer()
                self.bindings[key].append((part, path, schemes, flags, interaction))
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


# Label suffix, action, keyboard/mouse default, Xbox default (PS differs for Mind).
# The four Move labels use the SAME action with different composite indices.
REBIND = (
    ('Tags', 'Weapon/Tags', 'q', 'leftShoulder'),
    ('Sprint', 'Movement/Run', 'shift', 'leftStickPress'),
    ('Shoot', 'Weapon/Shoot', '<Mouse>/leftButton', 'rightTrigger'),
    ('Notes', 'UI/Notes', 'l', 'rightStickPress'),
    ('Inventory', 'UI/Inventory', 'i', 'dpad/down'),
    ('Map', 'UI/Map', 'm', 'dpad/up'),
    ('Interact', 'Interact/DefaultInteract', 'e', 'buttonWest'),
    ('Reload', 'Weapon/Reload', 'r', 'buttonEast'),
    ('Tablet', 'UI/Tablet', 'n', 'buttonNorth'),
    ('FastSlot', 'Inventory/UseSelectedSlot', 'f', 'buttonSouth'),
    ('Mindmap', 'UI/Mind', 'j', 'select'),
    ('MoveUp', 'Movement/Move', 'w', ''),
    ('Movedown', 'Movement/Move', 's', ''),
    ('MoveLeft', 'Movement/Move', 'a', ''),
    ('MoveRight', 'Movement/Move', 'd', ''),
    ('Prototype', 'Weapon/Slot1', '1', ''),
    ('Gun', 'Weapon/Slot2', '2', ''),
    ('PrototypeProjectile', 'Weapon/Silver', '3', ''),
    ('Barter', 'Interact/SecondInteract', 'e', 'buttonWest'),
    ('PrevItem', 'Inventory/PrevSlot', '<Mouse>/scroll/down', 'dpad/left'),
    ('NextItem', 'Inventory/NextSlot', '<Mouse>/scroll/up', 'dpad/right'),
    ('WeaponSelector', 'UI/WeaponSelector', '', 'rightShoulder'),
    ('Pause', 'UI/Pause', 'escape', 'start'),
    ('HideUI', 'UI/HideUI', 'f11', ''),
)
DIRECTIONS = ('up', 'down', 'left', 'right')


def check_rebind_defaults(bindings):
    rows = 0
    for suffix, name, desktop, pad in REBIND:
        for scheme, button in [('Keyboard', desktop), ('Gamepad_Xbox', pad), ('Gamepad_PlayStation', pad)]:
            if not button:
                continue
            keyboard = scheme == 'Keyboard'
            if name == 'UI/Mind' and scheme == 'Gamepad_PlayStation':
                button = 'touchpadButton'
            expected = button if button.startswith('<') else ('<Keyboard>/' if keyboard else '<Gamepad>/') + button
            records = bindings.get(name, [])
            if name == 'Movement/Move':
                part = suffix[4:].lower()
                index = DIRECTIONS.index(part) + 1
                if len(records) <= index or records[index] != (part, expected, '', 8, ''):
                    raise ValueError('Unexpected composite part: ' + suffix)
            elif keyboard and suffix in ('PrevItem', 'NextItem'):
                # The 1D axis header is not a physical button. Check its signed child.
                sign = 'negative' if suffix == 'PrevItem' else 'positive'
                if records[1:] != [('1D Axis', '1DAxis', '', 4, ''), (sign, expected, '', 8, '')]:
                    raise ValueError('Unexpected scroll direction: ' + suffix)
            else:
                # The game takes the first compatible binding, including ungrouped keyboard rows.
                hit = next((r for r in records if scheme in r[2] or (keyboard and not r[2])), None)
                if not hit or hit[1] != expected:
                    raise ValueError('Unexpected ' + scheme + ' default: ' + suffix)
            rows += 1
    if rows != 55:
        raise ValueError('Unexpected device count')
    for action, expected in [('Weapon/Aim', {'<Mouse>/rightButton', '<Gamepad>/leftTrigger'}),
                             ('UI/WeaponSelectorNavigation', {'<Gamepad>/rightStick'})]:
        if {r[1] for r in bindings.get(action, [])} != expected:
            raise ValueError('Unexpected non-rebindable binding: ' + action)
    return rows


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
PATCHED = '167cf6b8b5705c1ff22f7a2e1a1e4e4677ee6575dcd82c2ffb137c2dfe4fe719'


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
    for count, column in [(23, 2), (16, 3)]:
        require(struct.unpack_from('<I', settings, pos)[0] == count, 'Wrong rebind list size')
        pos += 4
        group = [row for row in REBIND if row[column]]
        require(len(group) == count, 'Wrong device row count')
        for suffix, expected, _, _ in group:
            key, pos = string(settings, pos)
            require(key.startswith('{UI.ControlsInfo.') and key.endswith('}'), 'Wrong action key')
            key = key[1:-1]
            label(key)
            name = action(settings, pos)
            require(key == 'UI.ControlsInfo.' + suffix and name == expected, 'Rebind label mismatch: ' + key)
            part = DIRECTIONS.index(suffix[4:].lower()) + 1 if name == 'Movement/Move' else 0
            require(struct.unpack_from('<ii', settings, pos + 12) == (int(bool(part)), part),
                    'Wrong composite index: ' + key)
            rebind[key] = name
            pos += 20
    require(len(rebind) == 24, 'Wrong number of distinct settings labels')
    require(pointer(asset(238018), 52) == (0, 244632), 'Unexpected rebind template')
    template = asset(244632)
    for pos in (64, 76, 112):  # action, key icon, rebind overlay
        check_font(template, pos)
    require(action(asset(238049), 40) == 'UI/Cancel' and action(asset(256940), 88) == 'UI/SetBindingsToDefault',
            'Wrong rebind footer')
    require(string(asset(256940), 36)[0] == '{UI.ControlsInfo.SettingsSetBindingsToDefault}',
            'Wrong reset label')
    fallback = 934 if patched else 933
    require(pointer(asset(930, 3), 460) == (0, fallback), 'Unexpected Chianti fallback')
    require(string(asset(934, 3), 28)[0] == 'NotoSansSC-Regular SDF', 'SC font not found')

    # Both Thoughts and the timed variant instantiate the same text controller.
    for panel in (249802, 248831):
        require(pointer(asset(panel), 68) == (0, 232075), 'Thought prefab changed')
    require(pointer(asset(232075), 44) == (0, 240780), 'Thought body changed')
    for pid in (240780, 236472, 237120, 238638, 242014, 242243, 247125, 251828, 252277, 257709):
        tmp = asset(pid)
        material = 988 if pid == 240780 else 990
        require(pointer(tmp, 16) == (1, 9709) and pointer(tmp, 96) == (3, 937)
                and pointer(tmp, 108) == (0, material), 'Unexpected thought/tag material')
    for material, offset in ((988, 352), (990, 284)):
        require(pointer(asset(material), offset) == (3, 38), 'Wrong projected font atlas')
    face = asset(937, 3)
    require(pointer(face, 404) == (0, 311 if patched else 314)
            and struct.unpack_from('<I', face, 420)[0] == 1
            and pointer(face, 440) == (0, 38), 'Unexpected dynamic thought font')
    require(pointer(asset(934, 3), 324) == (0, 311)
            and string(asset(311, 3), 0)[0] == 'NotoSansSC-Regular', 'Unexpected SC source')
    print('Thoughts: 2 panels, 1 body, 9 floating labels; primary source:',
          'Noto Sans SC' if patched else 'Vollkorn')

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

    # Check the selector center and all four slot transforms under one parent.
    # Right-stick angles use the vector from center to slot, not the list index.
    def local(buf, offset):
        file_id, pid = pointer(buf, offset)
        require(file_id == 0 and pid > 0, 'Expected a local selector reference')
        return asset(pid)

    def position(rect):
        require(pointer(rect, len(rect) - 52) == (0, 218430) and
                struct.unpack_from('<4f', rect, len(rect) - 40) == (0.5,) * 4, 'Unexpected wheel anchors')
        return struct.unpack_from('<ff', rect, len(rect) - 24)

    weapons = asset(230569)
    require(string(weapons, 28)[0] == 'WeaponSystemSettings', 'Wrong weapon settings')
    for offset, item, command in [(136, 'Silver', 'Silver'), (212, 'Spray', 'Slot1'), (252, 'Revolver', 'Slot2')]:
        value, end = string(weapons, offset)
        if item == 'Silver':
            end += 4  # WeaponSettingsInfo flag; inventory slots have no such field.
        require(value == item and action(weapons, end) == 'Weapon/' + command, 'Weapon shortcut mismatch: ' + item)
    wheel = asset(252397)
    require(string(wheel, 32)[0] == 'WeaponSelector' and struct.unpack_from('<I', wheel, 76)[0] == 4,
            'Wrong weapon wheel')
    cx, cy = position(local(wheel, 64))
    prefix = 'UI.WeaponSelectorTooltip.'
    require(string(weapons, 280)[0] == 'Revolver' and string(weapons, 292)[0] == '{' + prefix + 'Revolver}',
            'Unexpected revolver tag')
    label(prefix + 'Revolver')
    for i, (suffix, item, offset, dx, dy) in enumerate([
            ('EmptyWeapon', 'WeaponSlot2', 48, 0, 1), ('Silver', 'Silver', 56, -1, 0),
            ('Spray', 'Spray', 56, 1, 0), ('BareHand', None, 44, 0, -1)]):
        slot = local(wheel, 80 + 12 * i)
        control = local(slot, 92)
        text = local(slot, 104)
        require(pointer(slot, 16) == (1, 6190) and pointer(control, 0) == pointer(slot, 0), 'Wrong wheel slot')
        require(item is None or string(control, 32)[0] == item, 'Unexpected wheel item: ' + suffix)
        require(string(control, offset)[0] == '{' + prefix + suffix + '}', 'Unexpected wheel key: ' + suffix)
        require(pointer(text, 16) == (1, 9709) and pointer(text, 104) == (3, 931), 'Unexpected wheel font')
        x, y = position(local(local(slot, 0), 4))
        x, y = x - cx, y - cy
        require(x * dx + y * dy > 100 and abs(x * dy - y * dx) < 1, 'Wrong wheel direction: ' + suffix)
        label(prefix + suffix)
    require(len(used) == 107, 'Unexpected wheel label count')
    print('Wheel: up weapon slot, left projectile, right normal, down bare hands; 5 labels')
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
    print('Rebind defaults (keyboard/mouse + Xbox + PlayStation):', check_rebind_defaults(mapping.bindings))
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
