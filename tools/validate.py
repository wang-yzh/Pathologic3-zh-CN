"""Validate translation deltas against the user's own unmodified Steam files."""
import argparse
import hashlib
import re
import unicodedata
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('game', type=Path)
parser.add_argument('--update', action='store_true', help='refresh output hashes only')
args = parser.parse_args()
loc = args.game / 'Pathologic3_Data' / 'StreamingAssets' / 'Localizations'
controls = re.compile(r'<[^<>\r\n]+>|\{[^{}\r\n]+\}|\\[nrt]|\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}')

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def segments(text):
    # Adjacent split markers represent an intentional silent interval.
    parts = re.split(r'<split=[^>]+>', text)
    return [(bool(re.sub(r'<[^>]+>', '', part).strip()), controls.findall(part))
            for part in parts]

def cues(text):
    result = []
    for block in text.split(r'\n\n'):
        number, timecode, *body = block.split(r'\n')
        require(body and all(line.strip() for line in body), 'Empty subtitle cue: ' + number)
        result.append((number, timecode, [controls.findall(line) for line in body]))
    return result

def russian_video_hash(lines):
    # Keep both original branches intact until the normal cue and width checks pass.
    result = lines.copy()
    for clip in ('cutscene_intro_station', 'cutscene_simon2'):
        en, ru = ('{Videos.' + language + '.' + clip + '.Name} ' for language in ('English', 'Russian'))
        dest, = [i for i, row in enumerate(lines) if row.startswith(en)]
        source, = [row[len(ru):] for row in lines if row.startswith(ru)]
        first, second = cues(lines[dest][len(en):]), cues(source)
        require(len(first) == len(second) == 23 and first != second, 'Video timeline mismatch: ' + clip)
        result[dest] = en + source
    return sha('\r\n'.join(result).encode('utf-8-sig'))

def check_speakers(key, source, text, speakers):
    # A single take may contain several captions. Preserve who speaks in
    # each segment, including the two original spellings of Mark's label.
    original = re.findall(r'<b>(.*?)</b>', source)
    translated = re.findall(r'<b>(.*?)</b>', text)
    require(len(original) == len(translated), 'Speaker count mismatch: ' + key)
    for label, name in zip(original, translated):
        require(re.fullmatch(r'[一-龥·]+：', name), 'Invalid speaker label: ' + key)
        canonical = label.rstrip(':')
        require(speakers.setdefault(canonical, name) == name, 'Inconsistent speaker: ' + key)
    return len(translated)

def check_observer_echoes(dialogues):
    # The opening and the return to day one repeat six lines. The two longer
    # speeches continue past the shared line; don't overwrite their endings.
    intro = 'Dialogs2.Days.Intro.Intro_Maw.Intro_Maw_Worm_Watcher.'
    day = 'Dialogs2.Days.Day1.Day1_Q6_BurnBrideSaving.Day1_Q6_Worm_Watcher.'
    for a, b in [('16848', '11414'), ('59019', '12095'), ('23249', '12500'),
                 ('37203', '18981'), ('26996', '19071'), ('50884', '41839')]:
        first, repeat = dialogues[intro + a], dialogues[day + b]
        if a == '16848':
            first = '。'.join(first.split('。', 2)[:2]) + '。'
        elif a == '23249':
            first = first.split(r'\n\n', 1)[0]
        require(first == repeat, 'Worm echo mismatch: ' + day + b)


def check_story_terms(key, source, text, counts):
    # A single Russian title is rendered three ways in the English script.
    if re.search(r'\b(?:Beholders?|Observers?|Watchers?)\b', source):
        counts['observer'] += 1
        require('观察者' in text, 'Observer title mismatch: ' + key)
    if key.endswith(('Day10_Q11_Caretaker_NoEva.29331', 'Day10_Q11_Caretaker_NoEva.37417')):
        require('美在观者眼中' in text, 'Beholder idiom mismatch: ' + key)
    if key.endswith(('Day12_Q16_Simon_Simon.18986', 'Day12_Q16_Simon_Simon.39802')):
        require('观察雨滴' in text, 'Rain echo mismatch: ' + key)
    # Match whole words, not names like Notkin or generic lowercase kin.
    if 'Kin' in source:
        if re.search(r'\bKin\b', source):
            counts['Kin'] += 1
            require('部族' in text or '族人' in text, 'Missing Kin reference: ' + key)
            require('血亲' not in text or 'Kindred' in source, 'Kin confused with Kindred: ' + key)
        if re.search(r'\bKindred\b', source):
            counts['Kindred'] += 1
            # Vlad is speaking about his son, not the Foreman's bond.
            term = '亲骨肉' if 'Kindred blood' in source else '血亲'
            require(term in text, 'Kindred context mismatch: ' + key)
    if 'Living' in source and re.search(r'\b(?:House of|Home for) the Living\b', source, re.I):
        counts['shelter'] += 1
        require('活人之家' in text, 'Shelter name mismatch: ' + key)


# Some lines are riddles, or are deliberately misquoted and corrected in
# another branch. Keep the clue and the explanation in their own lines.
def check_wordplay(key, source, text):
    if 'oneirotect' in source.lower():
        require('造梦社' in text and '筑梦师' not in text, 'Oneirotects mismatch: ' + key)
    if '.Day11_Q15_Ospina_KilledFarkhad.' in key:
        name = '法尔哈德'
        # One English branch spells the reversed name without the k.
        has_alias = 'Dakhraf' in source or 'Dahraf' in source
        require((name[::-1] in text) == has_alias and
                (name in text) == ('Farkhad' in source), 'Story name mismatch: ' + key)
        if key.endswith('.65071'):
            require('倒过来' in text, 'Missing reversal clue: ' + key)
        if key.endswith(('.1905', '.9086')):
            require('誓' in text and '自杀' not in text, 'Broken vow mismatch: ' + key)
    if '.Day8_Q5_SteppeCitizen_What.' in key:
        require(('malghai' in text.lower()) == ('malghai' in source.lower()) and
                '帽' not in text and '顶' not in text, 'Premature reveal: ' + key)
    if '.Day8_Q5_' in key or '.Day8_Q18_Oyun_Famine.' in key:
        require(not re.search(r'[一-龥][A-Za-zÀ-ÿ]|[A-Za-zÀ-ÿ][一-龥]', controls.sub(' ', text)),
                'Steppe word spacing: ' + key)
    if 'oat talkh' in source or 'oat talh' in source:
        require('燕麦面包' in text, 'Bread name mismatch: ' + key)
    if '.Day2_Q11_Khan_SaveTheKid.' in key:
        ending = {'54881': 'disc', '904': 'discim', '2740': 'discimus'}.get(key.rsplit('.', 1)[1])
        if ending:
            require(re.findall(r'\bdisc[a-z]*\b', text) == [ending], 'Latin ending mismatch: ' + key)


def check_inspector(delta):
    # For this build the nine quarantine lines have additional recordings in
    # Inspector_New (03–11). Group by language as well as line, not by actor
    # alone: e.g. the wordplay in 15019 and 15037 differs between voice tracks.
    groups = {}
    total = 0
    for key, text in delta.items():
        lang = key.split('.')[1]
        if '.Inspector.Quarantine.' in key:
            take = re.search(r'_(0[1-9])-\d+_?\.Name$', key)
            require(take, 'Unknown quarantine take: ' + key)
            line = int(take[1]) + 2
        else:
            take = re.search(r'\.150(\d\d)(?:\.\d)?(?:_?\(\d\))?\.Name$', key)
            require(take, 'Unknown inspector take: ' + key)
            line = int(take[1])
        total += 1
        group = (lang, line)
        require(groups.setdefault(group, text) == text, 'Inspector take mismatch: ' + key)
        if line == 15:
            require(('Homo homini' in text) == (lang == 'English') and '仇敌' in text,
                    'Inspector language mismatch: ' + key)
        if line == 19:
            require(('绞索' in text) == (lang == 'English'), 'Inspector language mismatch: ' + key)
        if line == 37:
            require(('授业' if lang == 'English' else '撒谎') in text,
                    'Inspector language mismatch: ' + key)
    require((total, len(groups)) == (294, 82), 'Unexpected inspector coverage')
    print('Inspector takes:', total, 'language-specific groups:', len(groups))


def check_monologues(entries):
    # Compare only story titles, never the timing, labels or full dialogue:
    # the same character may tell a substantially different story in Russian.
    pairs = {}
    for key, text in entries:
        _, language, _, character, *_ = key.split('.')
        titles = re.findall('《([^《》]+)》', text)
        count = 0 if character in ('Mark', 'Oyun', 'Taya') else 2 if character == 'Grif' else 1
        require(len(titles) == text.count('《') == text.count('》') == count,
                'Monologue title count: ' + key)
        if character == 'Mark':
            role = '侏儒' if language == 'Russian' else '半人半兽'
            require(role in text, 'Monologue role mismatch: ' + key)
        takes = pairs.setdefault(character, {})
        require(language not in takes, 'Duplicate monologue: ' + key)
        takes[language] = (key, titles)
    require(len(pairs) == 25, 'Unexpected monologue count')
    distinct = {'Notkin': ('再添半个魂', '半魂帮'), 'Rubin': ('看守人', '侍奉者')}
    for character, takes in pairs.items():
        require(set(takes) == {'English', 'Russian'}, 'Missing monologue: ' + character)
        en_key, en = takes['English']
        ru_key, ru = takes['Russian']
        if character in distinct:
            left, right = distinct[character]
            require(en == [left], 'Monologue title mismatch: ' + en_key)
            require(ru == [right], 'Monologue title mismatch: ' + ru_key)
        else:
            require(en == ru, 'Monologue title mismatch: ' + ru_key + ' / ' + en_key)
    print('Character monologues:', len(pairs), 'English/Russian pairs')


def text_units(text):
    # An editorial budget, not measured pixels. Count punctuation and names,
    # not formatting tags. Treat ambiguous-width symbols as full width.
    plain = re.sub(r'<[^>]+>', '', text)
    return sum(1 if unicodedata.east_asian_width(c) in 'FWA' else 0.5 for c in plain)

def seconds(stamp):
    h, m, s, ms = map(int, re.split('[:,]', stamp))
    return h * 3600 + m * 60 + s + ms / 1000

def check_readability(key, text):
    timed = bounded = 0
    if ' --> ' in text:
        for block in text.split(r'\n\n'):
            number, clock, *body = block.split(r'\n')
            start, stop = map(seconds, clock.split(' --> '))
            widths = [text_units(line) for line in body]
            label = key + ' #' + number
            require(all(0 < w <= 16 for w in widths), 'Caption width: ' + label)
            require(sum(widths) <= 8 * (stop - start) + 1e-6, 'Caption speed: ' + label)
            timed += 1
    elif '<split=' in text:
        # The final segment has no end time. Do not guess it from another take.
        start = 0.0
        parts = re.split(r'<split=([0-9.]+)>', text)
        for part, end in zip(parts[::2], parts[1::2]):
            stop = float(end)
            require(stop >= start, 'Non-monotonic split: ' + key)
            if part.strip():
                require(text_units(part) <= 8 * (stop - start) + 1e-6, 'Split speed: ' + key)
                bounded += 1
            start = stop
    return timed, bounded

# Build 26404273: the first two source paths are absent from GameInputActions;
# the third is mouse-only, although the notification is for a gamepad.
action_fixes = {
    'Notifications.HintOpenMM.Description':
        ('UI/Tags', 'UI/Mind'),
    'Prologue.Notifications.Hints.Notification_Hint_Matches.Description':
        ('Weapon/Match', 'Inventory/UseSelectedSlot'),
    'Prologue.Notifications.Tutorial.Notification_PrototypeFogTutorial_Gamepad_Prologue.Description':
        ('Movement/Look', 'UI/WeaponSelectorNavigation'),
}

def expected_actions(key, text):
    if key not in action_fixes:
        return text
    before, after = ('<InputActions/' + name + '>' for name in action_fixes[key])
    require(text.count(before) == 1, 'Unexpected original input action: ' + key)
    return text.replace(before, after)

def check_prompt(key, source, text):
    if key.startswith('UI.ControlsInfo.'):
        require(text_units(text) <= 8, 'Control label width: ' + key)
        # The default Barter action has a Hold interaction on both devices.
        if '(Hold)' in source or key == 'UI.ControlsInfo.Barter':
            require('长按' in text or '按住' in text, 'Missing hold instruction: ' + key)
    if '<Key>' in source:
        require(re.search('[一-龥]', text), 'Missing key prompt: ' + key)
    for token in re.findall(r'(?i)\bhold\s+(<InputActions/[^>]+>)', source):
        require(re.search(r'(?:按住|长按)\s*' + re.escape(token), text), 'Missing hold instruction: ' + key)
    if '<InputActions/UI/WeaponSelector>' in source:
        require(re.search(r'(?:按住|长按)\s*<InputActions/UI/WeaponSelector>', text),
                'Missing weapon wheel hold: ' + key)
    if 'Notification_HowKillShabnak' in key and key.endswith('.Description'):
        require('射弹模式' in text, 'Missing projectile mode: ' + key)

def check_credits(key, value, delta):
    # Only translate job titles and headings, never contributor names or handles.
    if key.endswith('.Name'):
        require(key not in delta, 'Modified credit name: ' + key)
    if key.endswith('.Description'):
        require(re.search('[一-龥]', delta.get(key, '')), 'Missing credit role: ' + key)
    if not key.startswith('UI.Credits.AllCredits.'):
        return
    if '<>' not in value and not key.endswith('.VoiceActing'):
        require(key not in delta, 'Modified credit list: ' + key)
        return
    source = value.split(r'\n')
    target = delta.get(key, '').split(r'\n')
    require(len(source) == len(target), 'Credit line count mismatch: ' + key)
    headings = {'Masters of the Decree Icons', 'Steppe Voices', 'QA', 'CUTSCENE PRODUCTION',
                'TRAILER & VIDEO PRODUCTION', 'Director', 'Sound directors', 'Casting assistants', 'Actors'}
    for before, after in zip(source, target):
        name, sep, _ = before.partition('<>')
        if sep:
            prefix, _, job = after.partition('<>')
            require(name == prefix and after.count('<>') == 1 and re.search('[一-龥]', job),
                    'Credit name or role mismatch: ' + key)
        elif before in headings:
            require('<>' not in after and re.search('[一-龥]', after), 'Missing credit heading: ' + key)
        else:
            require(before == after, 'Credit sequence mismatch: ' + key)

# These nonempty base entries deliberately use the game's original text.
# Match by key, not by value, so an unrelated setting cannot slip through.
base_originals = {
    'Npcs.PlagueBachelor.Name', 'UI.CharacterWindow.Default.DefaultName',
    'UI.CurrentTime.CurrentTime', 'UI.Staffs.Resources.Commons.Header3',
}
for group, suffixes in {
    'AnisoQualityLevel': ('x1', 'x2', 'x4', 'x8', 'x16'),
    'AntialiasingType': ('FXAA', 'SMAA', 'TAAU'),
    'HDRPShadowFilteringMethod': ('PCF', 'PCSS'),
    'LanguageIds': ('German', 'Italian', 'Portuguese', 'Russian'),
    'UpscalingType': ('DLSS', 'FSR2'),
    'VSyncCount': ('Fourth', 'Half', 'Third'),
}.items():
    base_originals.update('UI.Menu.Settings.Values.' + group + '.' + name for name in suffixes)

# Build 26404273: these English UI fields are empty but have Russian text.
# Do not infer that any other blank is safe to fill, especially in subtitles.
balance_key = 'Prologue.Notifications.Tutorial.Notification_HUDBalanceTutorial_Prologue.Description'
extra_base = {'UI.Menu.Settings.OtherHint.HUDVariant', 'Probes.ProbeDefinition_MoldOnTheHouse.Name'}
extra_base.update('UI.ProbeMinigame.Labels.' + part for part in
                  ('TitleComplete', 'TitleLose', 'DescriptionComplete', 'DescriptionLose'))
for subject in ('HUDApathy', 'HUDBalance', 'HUDMania', 'HUDPolarity', 'PlayerStatsAmalgam', 'PlayerStatsHP'):
    extra_base.update('Prologue.Notifications.Tutorial.Notification_' + subject + 'Tutorial_Prologue.' + part
                      for part in ('Name', 'Description'))

# Only these fields have a same-key Russian source and a confirmed lookup.
lookup_sources = {'QuestMarkers.Old.Intro_Maw_QuestMarker_Center.Description'}
for node in ('Day8_Q5_MM_LooseBlood', 'Day10_Q1_LeapOfFaith.Day10_Q1_MM_EvaDied',
             'Day10_Q1_LeapOfFaith.Day10_Q1_MM_NoDeathStart', 'Day10_Q1_LeapOfFaith.Day10_Q1_MM_NoDeathFinal'):
    lookup_sources.update('ArchiveMinds.Old_New.' + node + '.' + field for field in ('Name', 'Description'))
patient_fields = {}
for person, name in [('Vasiliy', '菲拉特'), ('Tolkoviy', '尖锋'), ('Zhitochnik', '硬汉')]:
    node = 'MM_' + ('' if person == 'Vasiliy' else 'Sick') + person
    for field, phrase in [('Start.Name', name + '病了'), ('End.Name', name + '康复了'), ('Dead.Name', name + '死了'),
                          ('End.Description', '事实证明，诊断正确。'), ('Dead.Description', '事实证明，我误诊了。')]:
        patient_fields['Minds2.Hospital.Old.' + person + '.' + node + '_' + field] = phrase
lookup_sources.update(patient_fields)


def check_lookup_labels(labels):
    expected = {
        'UI.Menu.Main.PlayerProfiler': '玩家档案',
        'UI.Menu.Profiles.Profiles': '玩家档案',
        'UI.ControlsInfo.CharacterScreenOpenDossier': '打开人物档案',
        'UI.Notifications.Groups.Dossier': '打开人物档案 <InputActions/UI/CharacterScreen>',
        'UI.Notifications.Groups.DossierGamepad': '已添加人物档案',
        'UI.Menu.BottomButtons.ReadNote': '阅读笔记',
        'UI.ControlsInfo.PrevNote': '上一日',
        'UI.ControlsInfo.NextNote': '下一日',
        'Npcs.Maid.Name': '卡佩拉的女仆',
        'Npcs.Quests.Diseased.Name': '染疫者',
    }
    for key, value in {**expected, **patient_fields}.items():
        require(labels[key] == value, 'Lookup label mismatch: ' + key)
    for suffix, phrase in [('Doors_Tags_root_Locked.Description', '菲拉特'),
                           ('Neighbour_Tags_root_KnowsVasiliy.Description', '菲拉特'),
                           ('Neighbour_Tags_Neighbour.Description', '菲拉特'),
                           ('Day5_Q3_MM_MariaWaiting.Description', '岬角区'),
                           ('Day5_Q2_GrifBase.Description', '格里夫'),
                           ('Day8_Q5_MM_LooseBlood.Description', '牛血'),
                           ('Day10_Q1_MM_EvaDied.Description', '伊娃自尽'),
                           ('Intro_Maw_QuestMarker_Center.Description', '孩子们')]:
        key, = [k for k in labels if k.startswith(('ArchiveMinds.', 'QuestMarkers.Old.')) and k.endswith('.' + suffix)]
        require(phrase in labels[key], 'Lookup context mismatch: ' + key)


def add_lookups(lines, labels, path):
    # Only the listed build-specific references are verified. Never infer another name
    # from a similar suffix (in particular, don't swap the two letter variants).
    raw = path.read_text('ascii')
    require(sha(raw.encode('ascii')) == '7bbedd264f7456c6dcb24667daad143a84d9f4d809506071bbe98b1c0605dc03',
            'Unexpected lookup map for build 26404273')
    require(lines[-1] == '', 'Missing base line ending')
    existing = {row[1:].split('} ', 1)[0] for row in lines if row}
    added = []
    for row in raw.splitlines():
        target, source = row.split('\t')
        require(target not in existing, 'Conflicting lookup: ' + target)
        require(source in labels and re.search('[一-龥]', labels[source]), 'Missing lookup donor: ' + source)
        existing.add(target)
        added.append('{' + target + '} ' + labels[source])
    require(len(added) == 66, 'Unexpected lookup count')
    lines[-1:-1] = added
    print('Additional lookups: 9 intro, 4 letters, 43 mind map fields, 8 map markers, 2 NPCs')


def check_decrees(labels):
    vlad = labels['StaffCommands.Day3.DeathDecree.Name']
    for key in ('Notifications.Tutorial.Staff.Notification_RemoveVladDecree.Name',
                'Notifications.Tutorial.Staff.Notification_RemoveVladDecree.Description',
                'Minds2.Days.Day3.Day3_Q3_LayOffVlad.Day3_Q3_MM_Order.Description'):
        require(vlad == '全民接种' and vlad in labels[key] and '撤销' in labels[key], 'Revocation mismatch: ' + key)
    for day, number in enumerate(('三','四','五','六','七','八','九','十','十一'), 3):
        prefix = f'StaffCommands.Day{day}.Protocol{day}.'
        title = '首次试验接种' if day == 3 else f'第{number}天接种方案'
        require(labels[prefix + 'Name'] == title, 'Protocol day mismatch: ' + prefix + 'Name')
        office = '军医指挥部' if day == 11 else '应急指挥部'
        require(office in labels[prefix + 'Description'], 'Protocol authority mismatch: ' + prefix + 'Description')
    key = 'Minds2.Days.Day3.Day3_Q4.1_FirstVaccine.Day3_Q4.1_MM_FirstVaccine.Description'
    require('首次试验接种' in labels[key] and vlad not in labels[key], 'First vaccine mismatch: ' + key)
    for key, term in [('UI.Menu.BottomButtons.OpenStaffCommands', '更换法令'),
                      ('UI.Menu.BottomButtons.RemoveStaffCommand', '撤销法令'),
                      ('UI.ControlsInfo.StaffCarouselFilters', '切换筛选条件')]:
        require(labels[key] == term, 'Decree control mismatch: ' + key)


def check_command_labels(delta):
    # Six resources share identifiers between decree cards and inventory lists.
    for short, suffix in [('Equipment', 'Equipment'), ('Food', 'Food'), ('Fuel', 'Fuel'),
                          ('Medicals', 'Medical_Free'), ('Medicines', 'Medicines'),
                          ('Vigilantes', 'Vigilantes_Free')]:
        title = delta['UI.Headquarters.Resources.' + short]
        for prefix in ('UI.Headquarters.Cards.', 'UI.Staffs.Resources.Resources.', 'UI.Staffs.Cards.Resources.'):
            key = prefix + 'Staff_' + suffix
            ending = r'：\t' if prefix == 'UI.Staffs.Cards.Resources.' else ''
            require(delta[key] == title + ending, 'Command resource mismatch: ' + key)
    for legend, suffix in [('Legend1', 'Plague'), ('Legend2', 'Rebel')]:
        key = 'UI.Staffs.Graphs.Commons.' + legend
        require(delta[key] == delta['UI.Headquarters.Tendencies.' + suffix] ==
                delta['UI.Headquarters.Cards.Staff_' + suffix + '_Day'], 'Command graph mismatch: ' + key)
    for key, title in [('StaffCommands.Day3.EquipmentForFood.Name', 'Food'),
                       ('StaffCommands.Day6.FoodDistribution.Name', 'Food'),
                       ('StaffCommands.Day9.MobilisingVigilantes.Name', 'Vigilantes'),
                       ('StaffCommands.Day9.FuelCollection.Description', 'Vigilantes'),
                       ('StaffCommands.Day9.StreetPatrols.Description', 'Vigilantes')]:
        require(delta['UI.Headquarters.Resources.' + title] in delta[key], 'Decree wording mismatch: ' + key)

def check_action_labels(delta):
    # Button legends and the related in-window prompts must agree. Only
    # compare paired labels: one input action can mean different things in
    # other contexts, e.g. choosing vs confirming a diagnosis.
    buttons = 'UI.Menu.BottomButtons.'
    pairs = {
        'Analyser': 'Analyser.Buttons.Explore',
        'ChargeSprayWeapon': 'SprayWeaponCharger.Buttons.Charge',
        'CraftClearSlots': 'CraftWindow.Buttons.ClearCells',
        'CraftRecipes': 'CraftWindow.Buttons.ListOfRecipes',
        'CraftUseRecipes': 'CraftWindow.Buttons.UseRecipe',
        'EuthanasiaInject': 'Euthanasia.Titles.Button',
        'HideUI': 'ControlsInfo.HideUI',
        # These three action names come from the photo bar, not game saves.
        'Load': 'Photomode.Save.Load',
        'Save': 'Photomode.Save.Save',
        'Reset': 'Photomode.Save.Reset',
        'StartCraft': 'CraftWindow.Buttons.Making',
        'StartMicroscope': 'Microscope.ResearchButton',
        'TabletAllDays': 'Tablet.Titles.AllPatientsTab',
        'TabletDiagnosis': 'Tablet.Titles.ApproveDiagnosisButton',
        'TakeAll': 'LootWindow.Buttons.TakeAll',
        'Trade': 'TradeWindow.Buttons.Change',
    }
    links = [(buttons + key, 'UI.' + value) for key, value in pairs.items()]
    links.extend([
        ('UI.ControlsInfo.LoadSave', 'UI.Menu.LoadGame.Load'),
        ('UI.ControlsInfo.RemoveSave', 'UI.Menu.LoadGame.Delete'),
        ('UI.ControlsInfo.SamplesGather', 'UI.Microscope.GetSampleButton'),
        ('UI.ControlsInfo.CharacterScreenOpenDossier', 'UI.CharacterWindow.CharacterScreenHint.OpenDossier'),
        ('UI.ControlsInfo.InspectionSelectBodyPart', 'UI.Inspection.HintCamera.SelectMode'),
        ('UI.ControlsInfo.Tablet', 'UI.GameWindowSelector.Tablet'),
        ('UI.ControlsInfo.Mindmap', 'UI.GameWindowSelector.MindMap'),
        ('UI.ControlsInfo.Inventory', 'UI.GameWindowSelector.Inventory'),
        ('UI.Tablet.Seal.Interactable', buttons + 'TabletDiagnosis'),
        ('UI.Tablet.Seal.UnInteractable', 'UI.Tablet.Titles.DiagnosisApproved'),
        ('UI.Tablet.RightMenu.PersonalFile', 'UI.Tablet.PersonalFileWindow.PersonalFile'),
        ('UI.Tablet.RightMenu.PersonalFile', 'UI.Tablet.Titles.PersonalFile'),
        ('UI.Tablet.RightMenu.PersonalFile', 'UI.Notifications.Groups.PersonalFiles'),
    ])
    def label(key):
        return re.sub(r'^(?:<InputActions/[^>]+>|<Key>) *', '', delta[key])
    for first, second in links:
        require(label(first) == label(second), 'Action label mismatch: ' + first + ' vs ' + second)
    for first, second in [('FastSlot', 'NextItem'), ('FastSlot', 'PrevItem'), ('NextItem', 'PrevItem')]:
        require(label('UI.ControlsInfo.' + first) != label('UI.ControlsInfo.' + second),
                'Ambiguous quickslot: UI.ControlsInfo.' + first)
    require(label('UI.Tablet.ConclusionShort.Survived') != label('UI.Tablet.Seal.UnInteractable'),
            'Diagnosis result confused with submission: UI.Tablet.ConclusionShort.Survived')
    print('Paired action and chart labels:', len(links))

def check_travel(labels):
    # The stock help contradicts this build's pointer handling and input map.
    # Selecting an endpoint toggles a flag. Starting the day applies it.
    key = 'UI.MindWindow.MindTooltip.Description'
    help_text = labels[key]
    require('鼠标左键' in help_text and '右键' not in help_text and 'RMB' not in help_text
            and '变红' in help_text and '取消重置' in help_text, 'Reset help mismatch: ' + key)
    for suffix, text in [('ResetPlace.ResetQuest', '<Key> 标记重置'),
                         ('ResetPlace.RevertQuest', '<Key> 取消重置'),
                         ('Buttons.LeftDay', '前一天'), ('Buttons.RightDay', '后一天'),
                         ('Buttons.StartDay', '开始这一天')]:
        key = 'UI.MindWindow.' + suffix
        require(labels[key] == text, 'Day control mismatch: ' + key)
    key = 'UI.MindWindow.Buttons.StartDayWithHint'
    require(labels[key].endswith(labels['UI.MindWindow.Buttons.StartDay']), 'Day prompt mismatch: ' + key)
    key = 'UI.TimeSkip.Buttons.TimeSkip'
    require(labels[key].endswith(labels['UI.Interact.TimeSkip']) and '跳过时间' in labels[key],
            'Time skip mismatch: ' + key)
    tutorial = 'Notifications.Tutorial.Notification_'
    for suffix, words in [
        ('QuestResetTutorial', ('开始这一天之前', '标记重置')),
        ('QuestResetTutorial_Special', ('齿轮', '变红', '这一天开始', '第四天', '遗物')),
        ('MapAddPointTutorial', ('添加途经点', '再选一次路线终点', '撤掉最后一段路')),
        ('MapRemoveNavigationTutorial', (labels['UI.ControlsInfo.MapRemoveLastPoint'],
                                         labels['UI.ControlsInfo.MapRemoveAllPoints'])),
        ('MapStartNavigationTutorial', (labels['UI.ControlsInfo.MapStartNavigation'],)),
        ('ClockItemsInventory', ('遗物', '消耗品不能带到别的日子', '时钟')),
        ('AmalgamUsage', ('汞齐', '读取存档')),
    ]:
        key = tutorial + suffix + '.Description'
        require(all(word in labels[key] for word in words), 'Travel tutorial mismatch: ' + key)
    # Day4_2 uses a different field order and isn't in the 12 main definitions.
    for day, number in enumerate('一 二 三 四 五 六 七 八 九 十 十一 十二'.split(), 1):
        prefix = 'Days.Day' + str(day)
        for suffix, ending in [('.Name', ''), ('.Name_StartDay', '，')]:
            key = prefix + suffix
            require(labels[key] == '第' + number + '天' + ending, 'Chapter day mismatch: ' + key)
    print('Travel: 12 chapter pairs, 7 tutorials and separate reset/undo prompts')


def check_casebook(labels):
    # The keyboard and controller share these legends. Only discarding on
    # the controller requires a Hold; do not add it to the mouse legend.
    for suffix, word in [('TabletChoseSymptom', '勾选症状'), ('TabletDiscardSymptom', '划去症状')]:
        key = 'UI.ControlsInfo.' + suffix
        require(labels[key] == word, 'Symptom action mismatch: ' + key)
    key = 'Notifications.Tutorial.Notification_CasebookSymptomsTutorial.Description'
    require('鼠标左键勾选、右键划去' in labels[key] and '手柄轻按勾选、长按同一键划去' in labels[key],
            'Symptom controls mismatch: ' + key)
    for suffix, word in [('ConclusionShort.Survived', '诊断正确'), ('ConclusionShort.Died', '误诊'),
                         ('Seal.UnInteractable', '诊断已确认'), ('Titles.FilterInteractable', '已勾选')]:
        key = 'UI.Tablet.' + suffix
        require(labels[key] == word, 'Casebook state mismatch: ' + key)
    confirmed = 0
    for key, text in labels.items():
        if key.startswith(('Minds2.Hospital.', 'Prologue.Minds.Prologue_PartTwo_Hospital.')) and key.endswith('_MM_Diagnosed.Name'):
            subject = '菲拉特的' if '.Hospital_Vasiliy_MM_' in key else ''
            require(text == subject + labels['UI.Tablet.Seal.UnInteractable'], 'Chart confirmation mismatch: ' + key)
            confirmed += 1
    require(confirmed == 26, 'Unexpected chart confirmation count')
    # Some patient IDs contain an old day number. Use the separate arrival
    # labels, not the day embedded in the patient name or the quest ID.
    for day, number in enumerate('三四五六七八九十', 3):
        key = 'PersonalFiles.HospitalisationDate.Day' + str(day)
        require(labels[key] == '瘟疫第' + number + '天', 'Admission day mismatch: ' + key)
    for idx, patient, note in [('One', 'Day4.Liuta', 'Liuta'), ('Two', 'Day4.Schur', 'Schur'),
                               ('Three', 'Vasiliy', 'Vasiliy')]:
        key = 'Prologue.PersonalFiles.Patient' + idx + '.Name'
        require(labels[key] == labels['PersonalFiles.' + patient + '.Name'], 'Patient name mismatch: ' + key)
        key = 'PersonalFiles.ConclusionNotes.Survived.Prologue_Patient' + idx
        require(labels[key] == labels['PersonalFiles.ConclusionNotes.Survived.' + note], 'Repeated report mismatch: ' + key)
    # A correct diagnosis is not a guarantee of survival in the story.
    key = 'PersonalFiles.ConclusionNotes.Survived.Lada'
    require(labels['PersonalFiles.Day3.Lada.Name'] + '死了' in labels[key], 'Patient outcome mismatch: ' + key)
    print('Casebook: 26 confirmations, 8 admission days, 3 paired patient names and reports')


def check_dossiers(entries, labels):
    # Branches can contradict each other. Compare each day to its own source,
    # never to another outcome or to a day inferred from the key's name.
    prefix = 'UI.CharacterWindow.Tooltips.'
    numbers = '零 一 二 三 四 五 六 七 八 九 十 十一 十二'.split()
    total = dated = 0
    for key, source in entries:
        total += 1
        text = labels[key]
        days = re.findall(r'\bDay (\d+)\b', source)
        expected = ['第' + numbers[int(day)] + '天' for day in days]
        require(re.findall(r'第[零〇一二三四五六七八九十两\d]+[天日]', text) == expected,
                'Dossier date mismatch: ' + key)
        if not days:
            continue
        dated += 1
        day, = expected
        if source.startswith('On Day '):
            valid = text.startswith(day + '，')
        elif source.startswith(('Since Day ', 'Has been dead since Day ')):
            valid = text.startswith('从' + day + '起')
        elif source.startswith('By Day '):
            valid = text.startswith('到' + day + '，')
        elif source.startswith('Before Day '):
            valid = day + '之前' in text
        elif source.startswith('After Day '):
            valid = text.startswith(day + '过后')
        elif source.startswith('On the night of Day '):
            valid = text.startswith(day + '夜里')
        else:
            valid = key.startswith(prefix + 'InvestigatorTooltips.') and day + '的事' in text
        require(valid, 'Dossier time relation mismatch: ' + key)
    require((total, dated) == (321, 252), 'Unexpected dossier coverage')
    for suffix, name in [
        ('AglayaTooltips.Sister', '姐姐妮娜'), ('VictorTooltips.Nina', '妮娜·凯娜'),
        ('AndreyTooltips.Arrest', '彼得'), ('AndreyTooltips.DeathTwo', '彼得'),
        ('PetrTooltips.Capture', '安德烈'), ('PetrTooltips.DeathTwo', '安德烈'),
        ('PetrTooltips.Escape', '安德烈'), ('PetrTooltips.Replacement', '安德烈'),
    ]:
        key = prefix + suffix
        require(name in labels[key], 'Dossier character mismatch: ' + key)
    print('Character dossiers:', total, 'with explicit day:', dated)


def check_place_names(lines, delta):
    # Match only location and marker *titles*, never words in running text.
    # For example, a capitalized Rod in dialogue may refer to a metal rod.
    def normalize(title):
        title = title.strip().casefold().replace('’', "'").replace('"', '')
        return title[4:] if title.startswith('the ') else title

    places, markers = {}, []
    for line in lines:
        if not line.startswith(('{Locations.', '{QuestMarkers.', '{Prologue.QuestMarkers.')):
            continue
        key, source = line[1:].split('} ', 1)
        if not key.endswith('.Name') or not source.strip() or key not in delta:
            continue  # check_coverage handles omissions
        title = normalize(source)
        if key.startswith('Locations.'):
            description = key[:-4] + 'Description'
            require(description not in delta or delta[description] == delta[key], 'Location description mismatch: ' + description)
            require(places.setdefault(title, delta[key]) == delta[key], 'Location title mismatch: ' + key)
        else:
            markers.append((key, title))

    aliases = {
        'station': 'train station', 'broken heart pub': 'broken heart',
        'shekhen': 'shekhen, steppe village', 'steppe village': 'shekhen, steppe village',
        "bad grief's nest": "grief's lair", "stamatin's attic": "stamatin's loft",
        "capella's wing": "lump, capella's wing", 'spleen district': 'spleen',
    }
    other = {}
    matched = 0
    for key, title in markers:
        title = aliases.get(title, title)
        if title in places:
            require(delta[key] == places[title], 'Marker destination mismatch: ' + key)
            matched += 1
        else:
            require(other.setdefault(title, delta[key]) == delta[key], 'Marker title mismatch: ' + key)
    print('Marker titles:', len(markers), 'including', matched, 'matched to map locations')

def check_wheel(labels):
    controls = {'Aim': '按住瞄准', 'Sprint': '冲刺（键盘按住）', 'Reload': '左轮手枪装弹',
                'WeaponSelector': '按住打开武器轮盘', 'PrototypeProjectile': '原型机：射弹模式'}
    wheel = {'BareHand': '徒手', 'EmptyWeapon': '空武器槽', 'Revolver': '左轮手枪',
             'Spray': '原型机（常规模式）', 'Silver': '原型机（射弹模式）'}
    for prefix, table in [('UI.ControlsInfo.', controls), ('UI.WeaponSelectorTooltip.', wheel)]:
        for suffix, value in table.items():
            require(labels[prefix + suffix] == value, 'Weapon label mismatch: ' + prefix + suffix)
    tutorial = 'Notifications.Tutorial.Notification_'
    prologue = 'Prologue.' + tutorial
    for key in [tutorial + 'GunBasicsTutorial.Description', prologue + 'BanditsSurrenderTutorial_Prologue.Description',
                'Prologue.Notifications.Hints.Notification_Hint_Bluff.Description']:
        require('按住 <InputActions/Weapon/Aim>' in labels[key], 'Aim hold mismatch: ' + key)
    for stem, direction, target in [(tutorial + 'GunBluffGamepadTutorial', '向上', '左轮手枪'),
                                    (prologue + 'BanditsTutorial_Gamepad_Prologue', '向上', '左轮手枪'),
                                    (prologue + 'PrototypeFogTutorial_Gamepad_Prologue', '向右', '常规模式'),
                                    (tutorial + 'HowKillShabnakGamepad', '向左', '射弹模式')]:
        key = stem + '.Description'
        text = labels[key]
        require(0 <= text.find(direction) < text.find(target) < text.find('松开轮盘键确认'),
                'Wheel selection mismatch: ' + key)
    for stem, terms in [('GunFleeTutorial', ('键盘按住', '手柄按一下切换')),
                        ('FindProbe', ('原型机', '响声越大', '离疫源就越近')),
                        ('UseProbe', ('花旁', '孢子', '原型机', '别跑远')),
                        ('ProbeLose', ('移开视线', '离疫源太远')),
                        ('ProbeComplete', ('静水居', '长嘴蒸馏器', '制备弹药'))]:
        key = tutorial + stem + '.Description'
        require(all(t in labels[key] for t in terms), 'Field tutorial mismatch: ' + key)
    markers = 'QuestMarkers.Days.Day0.Day0_Q14_SilverBulletTutorial.Day0_Q14_'
    for stem, terms in [('Stillwater_FirstProbe', ('静水居', '长嘴蒸馏器', '制备弹药')),
                        ('PlagueQuarter', ('只有一发', '明天就会失效', '沙布纳克'))]:
        key = markers + stem + '.Description'
        require(all(t in labels[key] for t in terms), 'Projectile marker mismatch: ' + key)


def check_patrol(labels):
    patrol = 'Dialogs2.Days.Day0.Day0_Q13_RevolverTutorial.Day0_Q13_Patrolman_Rebel.'
    # Two things followed by a list of three is an intentional joke.
    for n, terms in [('45749', ('两样', '脸面、性命，还有子弹')), ('49612', ('三样',)),
                     ('53364', ('初演者', '左轮手枪'))]:
        key = patrol + n
        require(all(t in labels[key] for t in terms), 'Patrol dialogue mismatch: ' + key)
    for first, second in [('13643', '41105'), ('27750', '31862')]:
        key = patrol + first
        require(labels[key].split(r'\n\n')[-1] == labels[patrol + second].split(r'\n\n')[-1],
                'Patrol echo mismatch: ' + key)
    stem = 'Dialogs2.Days.Day0.Day0_Q14_SilverBulletTutorial.Day0_Q14_Changeling_KillShabnak.'
    require(labels[stem + '18124'].endswith(labels[stem + '7910'].split(r'\n\n')[-1]),
            'Flower echo mismatch: ' + stem + '18124')


def check_blok_voice(key, text):
    # Different divisions, military sayings and orders in the two performances.
    if '.Characters.Alexander_Blok.All.' not in key:
        return
    terms = {'Eng_Blok_07': '挥霍', '11006': '喝酒', 'Eng_Blok_08': '烈火', '11007': '战争之神',
             'Eng_Blok_10': '第四师', '11009': '第二师', 'Eng_Blok_11': '三个蠢货', '11010': '五个蠢货',
             'Eng_Blok_12': '传令兵', '11011': '联络断了', 'Eng_Blok_15': '悬崖', '11014': '绞索',
             'Eng_Blok_18': '谋划', '11017': '四份', 'Eng_Blok_19': '雪', '11018': '山雀'}
    term = terms.get(key.split('.')[-2])
    require(not term or term in text, 'Blok voice mismatch: ' + key)


def check_profiles(labels):
    expected = {
        'UI.Menu.BottomButtons.ProfileStart': '进入玩家档案',
        'UI.Menu.Profiles.DeleteButton': '<InputActions/UI/ConfirmDialog> 确认删除',
        'UI.Menu.Profiles.NotDeleteButton': '<InputActions/UI/Cancel> 取消',
        'UI.Menu.LoadGame.Load': '读取存档',
        'UI.Menu.LoadGame.Delete': '删除此存档',
        'UI.Photomode.Save.Load': '读取拍照预设',
        'UI.Photomode.Save.Save': '保存拍照预设',
        'UI.Photomode.Save.Reset': '重置拍照预设',
        'UI.Photomode.Camera.LoadCameraPosition': '读取机位',
        'UI.Photomode.Camera.SaveCameraPosition': '保存机位',
        'UI.Photomode.Camera.ResetCameraPosition': '重置机位',
        'UI.Photomode.Lights.CameraToLight': '将相机移至光源',
        'UI.Photomode.Lights.LightToCamera': '将光源移至相机',
    }
    for key, value in expected.items():
        require(labels[key] == value, 'Save or photo action mismatch: ' + key)
    key = 'UI.Menu.Profiles.DeleteDescription'
    require(all(x in labels[key] for x in ('玩家档案', '全部存档', '无法恢复')), 'Profile warning mismatch: ' + key)
    for level, title in [('Easy', '兵（简单）'), ('Normal', '棋子（标准）'), ('Hard', '王后（困难）')]:
        key = 'UI.DifficultyWindow.Difficulty.' + level
        require(labels[key] == title, 'Difficulty mismatch: ' + key)
    for suffix, term in [('EasyDescription.Three', '躁狂不会造成伤害'), ('EasyDescription.Five', '只有自尽'),
                         ('NormalDescription.Two', '部分保留'), ('NormalDescription.Three', '躁狂会损害健康'),
                         ('HardDescription.TwoTwo', '很难奔跑'), ('HardDescription.Four', '汞齐容器极易破碎')]:
        key = 'UI.DifficultyWindow.Difficulty' + suffix
        require(term in labels[key], 'Difficulty effect mismatch: ' + key)
    key = 'Notifications.Tutorial.Notification_AmalgamUsage.Description'
    require('死后读取存档' in labels[key], 'Death cost mismatch: ' + key)


def check_clock_dialogue(labels):
    tutorial = 'Dialogs2.Days.Day0.Day0_Q0_TimeManagementTutorial.Day0_Q0_Shadows_TimeManagementTutorial.'
    for intro, tail in [('14249', '44032'), ('34083', '44032'), ('55479', '20628'), ('62010', '56546')]:
        key = tutorial + intro
        require(labels[key].endswith(r'\n\n' + labels[tutorial + tail]), 'Amalgam echo mismatch: ' + key)
    clock = 'Dialogs2.Days.Day5.Day5_Q5.1_TimeTravelTutorial.Day5_Q5.1_Shadows_TimeTravel.'
    for number, term in [('13089', '镜花水月'), ('19861', '镜子打碎'), ('21212', '光室'),
                         ('25805', '换一天过'), ('51488', '换一天过')]:
        key = clock + number
        require(term in labels[key], 'Clock dialogue mismatch: ' + key)
    for number in ('25368', '26962', '62375', '6289'):
        key = clock + number
        require(labels[key].endswith('您是那具倒在地上、血流不止的躯体？还是说，您仍在静水居，凝视着一座钟？'),
                'Clock echo mismatch: ' + key)
    for number in ('49072', '57499'):
        key = 'Dialogs2.Shadows.Shadows_OneLastWarning.' + number
        require(all(t in labels[key] for t in ('最后的机会', '死时没有汞齐', '记忆', '抹去')),
                'Last warning mismatch: ' + key)


def check_player_takes(lines):
    groups = {}
    count = 0
    for key, text in lines.items():
        match = re.fullmatch(r'Voiceover\.Russian\.Player\.Mind_Reactions\.(.+)\.RU_Bakalavr_(\d+)-(\d+)\.Name', key)
        if not match:
            continue
        section, number, take = match.groups()
        # 180-2 contains the line from 181, not the question in 180-1 and 180-3.
        if (section, number, take) == ('Shabnak_Stun', '180', '2'):
            number = '181'
        require(groups.setdefault((section, number), text) == text, 'Player take mismatch: ' + key)
        count += 1
    require((count, len(groups)) == (532, 176), 'Unexpected Russian player reactions')
    print('Russian player reactions:', count, 'takes in', len(groups), 'groups')


def check_barter(labels):
    # Entering barter and completing a trade use different actions. Discard
    # removes the item; neither quick move nor split is a discard operation.
    expected = {
        'UI.Interact.Trade': '以物易物',
        'UI.Menu.BottomButtons.Trade': '确认交易',
        'UI.ContextMenu.Items.FastMove': '快速移动',
        'UI.ContextMenu.Items.FastMoveBack': '快速移动',
        'UI.ContextMenu.Items.Drop': '永久丢弃',
        'UI.ContextMenu.Items.Split': '拆分堆叠',
        'UI.Inventories.DividePanel.Title': '拆分堆叠',
        'UI.ContextMenu.Items.Use': '使用物品',
        'UI.ControlsInfo.UseItem': '使用物品',
        'UI.ControlsInfo.ContextMenu': '物品菜单',
        'UI.Menu.BottomButtons.ContextMenu': '物品菜单',
        'UI.ControlsInfo.Loot': '拿取物品',
        'UI.ControlsInfo.AddToSlot': '放入快捷栏',
        'UI.DifficultyWindow.DifficultyMenuItems.GameProfile': '玩家档案',
        'UI.Menu.Profiles.DeleteProfile': '删除玩家档案',
        'UI.Menu.BottomButtons.ProfileDelete': '删除玩家档案',
    }
    for key, text in expected.items():
        require(labels[key] == text, 'Inventory action mismatch: ' + key)
    for suffix, terms in [('HowToBuy', ('对方的背包', '对方的交易栏')),
                          ('HowToSell', ('自己的背包', '我这边的交易栏')),
                          ('Price', ('总价至少', '背包', '放得下'))]:
        key = 'Notifications.Tutorial.Notification_Barter' + suffix + 'Tutorial.Description'
        require(all(term in labels[key] for term in terms), 'Barter help mismatch: ' + key)
    # The quest checks ordinary Tabacco in Backpack, not the Fast1..4 slots.
    key = 'Minds2.Days.Day6.Day6_Q10_ChildFaceStealing.Day6_Q10_3.Day6_Q10_3_MM_NoMask.Description'
    item = labels['Items.Metabolism.Tabacco.Name']
    require(item == '烟草' and '五份' + item + '换一副面具' in labels[key] and '背包' in labels[key]
            and '衣袋里的不算' in labels[key] and '颠茄' not in labels[key], 'Mask objective mismatch: ' + key)


def check_trade_dialogue(labels):
    grif = 'Dialogs2.Days.Day5.Day5_Q11_TradeWithGrif.Day5_Q11_Grif_Trade.'
    masks = 'Dialogs2.Days.Day6.Day6_Q10_ChildFaceStealing.Day6_Q10_SoulAndHalves_'
    for key, other in [(grif + '9819', grif + '11301'),
                       (masks + 'Trophies.51354', masks + 'Barter.55942')]:
        require(labels[key] == labels[other], 'Trade echo mismatch: ' + key)
    for number in ('3176', '5161', '6984'):
        key = grif + number
        require('拔光了毛，丢进锅里熬汤' in labels[key], 'Trade threat mismatch: ' + key)
    for part, term in [('Trophies.46083', '一巴掌'), ('Trophies.62748', '一巴掌'),
                       ('Trophies.49371', '五根，五份'), ('Trophies.51354', '五份烟草'),
                       ('Barter.8204', '五份烟草'), ('Barter.49177', '天黑以前')]:
        key = masks + part
        require(term in labels[key], 'Mask barter mismatch: ' + key)


def check_grief_voice(key, text):
    # The English and Russian performances tell different jokes at these IDs.
    for language, prefix, terms in [('English', 'Eng_BadGrief_', {'01': '大智若愚', '02': '天堂', '19': '瘤子', '24': '傻子'}),
                                    ('Russian', 'BadGrief', {'01': '公鸡', '02': '十字', '19': '周二', '24': '脑子'})]:
        stem = 'Voiceover.' + language + '.Characters.Grif.All.' + prefix
        if key.startswith(stem):
            term = terms.get(key[len(stem):].split('.')[0])
            require(not term or term in text, 'Grief voice mismatch: ' + key)


def check_inventory(labels):
    tip = 'UI.Inventories.ItemTooltips.Item'
    fields = {
        'HealthTooltip': '健康：<value>', 'WeaponAmmoTooltip': '子弹：<value>',
        'NegativeMetabolistTooltip': '淡漠：<value>', 'PositiveMetabolismTooltip': '躁狂：<value>',
        'SilverBulletAmmoTooltip': '饱和度：<value>', 'SilverBulletAvailableTooltip': '弹药：',
        'SilverBulletAvailable': '已制备', 'SilverBulletNotAvailable': '未制备', 'CostTooltip': '价值：',
    }
    for suffix, expected in fields.items():
        key = tip + suffix
        require(labels[key] == expected, 'Inventory field mismatch: ' + key)

    # Both stations use UI/ChargeSprayWeapon. One refills the Prototype and
    # the other prepares the single-use projectile; their labels must differ.
    headers = 'UI.InteractObjects.InteractObjectHeaders.'
    generator = 'UI.SprayWeaponBulletGenerator.'
    charge = 'UI.SprayWeaponCharger.'
    tutorial = 'Notifications.Tutorial.Notification_'
    for key, expected in [
        (headers + 'Craft', labels['UI.Menu.BottomButtons.StartCraft']),
        (headers + 'Analyser', labels['UI.Menu.BottomButtons.Analyser'] + '物品'),
        (headers + 'SprayWeaponCharger', '装填原型机'),
        (headers + 'SprayWeaponBulletGenerator', '制备' + labels['Items.BulletGenerator.SilverBullet.Name']),
        (charge + 'Buttons.Charge', '装填'), (generator + 'Buttons.Generate', '制备弹药'),
        (generator + 'Labels.HasBeenPrepared', labels[tip + 'SilverBulletAvailable']),
        (generator + 'Labels.Probe', labels['Items.BulletGenerator.Probe.Name']),
        (charge + 'Labels.Material', labels['UI.CraftWindow.Labels.Ingredients']),
    ]:
        require(re.sub(r'^<InputActions/[^>]+> *', '', labels[key]) == expected,
                'Station label mismatch: ' + key)
    for suffix in ('Charge', 'ChargeSockets', 'ChargeButton'):
        key = tutorial + 'SprayWeapon' + suffix + 'Tutorial.Name'
        require(labels[key] == labels[headers + 'SprayWeaponCharger'], 'Charger tutorial mismatch: ' + key)
    for suffix in ('Name', 'Description'):
        key = tutorial + 'PrototypeEmpty.' + suffix
        require('饱和度' in labels[key] and '归零' in labels[key], 'Prototype gauge mismatch: ' + key)
    for device in ('', 'Gamepad'):
        key = tutorial + 'HowKillShabnak' + device
        require(labels[key + '.Name'] == labels[tutorial + 'FindProbe.Name'],
                'Projectile tutorial mismatch: ' + key + '.Name')
        require('只有一次机会' in labels[key + '.Description'],
                'Projectile tutorial mismatch: ' + key + '.Description')


def check_samples(labels):
    # Test status independently of the result. Some products change name
    # after analysis; the four possible surgery outcomes share one title.
    items = {key.split('.')[-2]: key for key in labels if key.startswith('Items.') and key.endswith('.Name')}
    require(len(items) == 185, 'Unexpected or ambiguous inventory names')
    examined = 0
    for name, key in items.items():
        original = re.sub(r'_(Analyser|Analysed)$', '', name)
        changed = original != name
        require(('已检验' in labels[key]) == changed, 'Sample status mismatch: ' + key)
        if not changed:
            continue
        examined += 1
        if original.startswith('Day9_Q1_BloodSamples'):
            original = 'Day9_Q1_BloodSamplesNotTested'
        if original in ('Day4_Q16_PlagueWater', 'Day4_Q16_PureWater'):
            expected = '水样'
        elif original == 'Day3_Q4_Vaccine':
            expected = '“死人粥”'
        else:
            require(original in items, 'Missing source item: ' + key)
            expected = labels[items[original]]
        require(labels[key] == expected + '（已检验）', 'Examined item mismatch: ' + key)
    require(examined == 24, 'Unexpected examined item count')
    for name, day in [('Day7_Q13_BullSampleOne', '一'), ('Day8_Q15_BullSampleTwo', '二'),
                      ('1_BullSampleThree', '三')]:
        key = items[name]
        elapsed = '两' if day == '二' else day
        require('第' + day + '次' in labels[key] and '感染' + elapsed + '天' in labels[key[:-4] + 'Description2'],
                'Bull sample order mismatch: ' + key)
    for branch, donors in [('Failed', ()), ('Yulia', ('尤利娅',)), ('Rubin', ('鲁宾',)),
                           ('YuliaRubin', ('尤利娅', '鲁宾'))]:
        key = items['Day9_Q1_BloodSamples' + branch + '_Analyser'][:-4] + 'Description'
        found = tuple(name for name in ('尤利娅', '鲁宾') if name in labels[key])
        require(found == donors and labels[key].startswith('配血成功！' if donors else '全不相容！'),
                'Blood sample result mismatch: ' + key)
    print('Examined items:', examined, 'including 3 sequential samples and 4 blood test outcomes')


def check_recipe_effects(labels):
    # A recipe note and its unlocked recipe must describe the same effect.
    # These are UI descriptions, not guarantees of exact in-game multipliers.
    notes = 0
    for key, text in labels.items():
        if not key.startswith('Items.CraftRecipes.') or not key.endswith('_RecipeItem.Description'):
            continue
        name = key.split('.')[2][:-len('_RecipeItem')]
        recipe = 'CraftRecipes.' + name + '_CraftRecipe.Description'
        if name == 'MicroscopeReagentItem':
            valid = all('显微镜' in t and '检验样本' in t for t in (text, labels[recipe]))
        else:
            valid = text.endswith('。' + labels[recipe] + '。')
            if '躁狂' in labels[recipe]:
                valid = valid and text.startswith('兴奋剂。')
            if '淡漠' in labels[recipe]:
                valid = valid and text.startswith('镇静剂。')
        require(valid, 'Recipe effect mismatch: ' + key)
        notes += 1
    require(notes == 13, 'Unexpected recipe note count')
    for state, products in [
        ('淡漠', 'Bromide Katver Meradorm Morphine Morphine_Strong Relaxant Sedative'),
        ('躁狂', 'BachelorBrew Etorphine KhatangherHeart OdongMixture SteppeBubyldak Stimulant '
                 'Strychnin Strychnin_Strong Taurine Tvirin'),
    ]:
        for product in products.split():
            key = 'CraftRecipes.' + product + '_CraftRecipe.Description'
            require(labels[key].endswith('增加' + state), 'Crafting polarity mismatch: ' + key)
    print('Recipe effects:', notes, 'notes and 17 mood directions')


def check_recipe_names(delta):
    # These names were paired using the output item in the game's recipe data.
    # Do not guess the product from a similarly named file or an ingredient.
    products = {
        'AllergenicTobacco': 'Days.Day2.Day2_Q12_1_Incense.Day2_Q12_1_AllergenicTobacco',
        'MicroscopeReagentItem': 'Ammos.MicroscopeAmmo',
    }
    for name in ('Health_Handicraft', 'Health_HealingCream', 'Health_Pharmaceutical'):
        products[name] = 'Health.' + name
    for name in ('BachelorBrew', 'Bromide', 'Etorphine', 'Katver', 'KhatangherHeart', 'Meradorm',
                 'Morphine', 'Morphine_Strong', 'OdongMixture', 'Relaxant', 'Sedative', 'SteppeBubyldak',
                 'Stimpack', 'Stimulant', 'Strychnin', 'Strychnin_Strong', 'Taurine', 'Tvirin'):
        products[name] = 'Metabolism.' + name
    for name, product in products.items():
        key = 'CraftRecipes.' + name + '_CraftRecipe.Name'
        item = 'Items.' + product + '.Name'
        if key in delta and item in delta:
            title = delta[item]
            if name == 'BachelorBrew' and title.startswith('“') and title.endswith('”'):
                title = title[1:-1]
            require(delta[key] == title, 'Recipe product mismatch: ' + key)
    for key, text in delta.items():
        if key.startswith('Items.CraftRecipes.') and key.endswith('_RecipeItem.Name'):
            recipe = 'CraftRecipes.' + key.split('.')[2][:-len('_RecipeItem')] + '_CraftRecipe.Name'
            require(recipe in delta and text == '配方：' + delta[recipe], 'Recipe note mismatch: ' + key)

# Build 26404273: a distinct Russian take with same-key Russian text,
# a matching animation entry and a separate voice-bank clip. No timing tags.
laska_key = 'Voiceover.Russian.Characters.Laska.All.09028.1.Name'

def check_coverage(table, key, value, delta):
    if table == 'English_Subtitles' and key == laska_key:
        require(value == '' and re.search('[一-龥]', delta.get(key, '')),
                'Missing Russian subtitle: ' + key)
        require(text_units(delta[key]) <= 12, 'Long Russian subtitle: ' + key)
        return
    # Reject omissions even under --update: recalculating a hash must not
    # legitimize accidentally dropping a completed group from a TSV.
    if table == 'English' and key in lookup_sources:
        require(value == '' and re.search('[一-龥]', delta.get(key, '')), 'Missing supplemental lookup: ' + key)
        return
    if table == 'English' and key in extra_base:
        require(value == '' and re.search('[一-龥]', delta.get(key, '')), 'Missing supplemental UI: ' + key)
        if key == balance_key:
            require('按住' in delta[key] or '长按' in delta[key], 'Missing hold instruction: ' + key)
        return
    if not value.strip():
        require(key not in delta, 'Modified blank: ' + key)
        return
    if table == 'English' and key.startswith('UI.Credits.'):
        check_credits(key, value, delta)
        return
    if table == 'English' and key in base_originals:
        require(key not in delta, 'Modified original label: ' + key)
        return
    if table == 'English' and '<InputActions/' in value:
        require(re.search('[一-龥]', delta.get(key, '')), 'Missing Chinese input prompt: ' + key)
    if table == 'English' and key.startswith(('UI.ControlsInfo.', 'UI.WeaponSelectorTooltip.')):
        require(re.search('[一-龥]', delta.get(key, '')), 'Missing Chinese control: ' + key)
    if table == 'English' and key.startswith('Notifications.'):
        require(key in delta, 'Missing notification: ' + key)
    if table == 'English' and key.startswith(('Minds2.', 'QuestMarkers.', 'Note.',
                                               'ArchiveMinds.', 'ArchiveMarkers.', 'ArchiveDialogs.')):
        require(key in delta, 'Missing task, marker or note: ' + key)
    if table in ('English', 'English_Dialogs') and key.startswith('Prologue.'):
        require(key in delta, 'Missing prologue text: ' + key)
    if table == 'English':
        require(key in delta, 'Missing base translation: ' + key)
        if key == 'UI.Menu.LoadGame.SaveDateTimeFormat':
            # Its placeholders are checked by the control sequence check below.
            return
        if value == '...':
            require(delta[key] == '……', 'Modified silence: ' + key)
        else:
            require(re.search('[一-龥]', delta[key]), 'Missing Chinese base text: ' + key)
    if table != 'English_Dialogs':
        return
    if key.startswith('ArchiveDialogs.'):
        # The Test tree also contains complete scenes and directions to stashes.
        # Exclude only the known scaffolding, not the whole tree.
        if key.startswith(('ArchiveDialogs.Test.Candela_Test.', 'ArchiveDialogs.Test.StaffResources_Test.',
                           'ArchiveDialogs.Test.Test2.', 'ArchiveDialogs.Test.Test2_-_(1).',
                           'ArchiveDialogs.Test.TestExpression.', 'ArchiveDialogs.Test.Test_01.',
                           'ArchiveDialogs.Test.Test_Reply.', 'ArchiveDialogs.Day1.Eva_Morning_11.',
                           'ArchiveDialogs.Day1.Eva_Morning_12.')):
            require(key not in delta, 'Modified archive test node: ' + key)
            return
        if key in ('ArchiveDialogs.Day9.Day9_Q1_Katerina_NewQuestions.50670',
                   'ArchiveDialogs.Eva_Saved.24416'):
            require(key not in delta, 'Modified deleted dialogue: ' + key)
            return
        if key.startswith('ArchiveDialogs.Hospitals.') and value in ('?', '-'):
            require(key not in delta, 'Modified hospital placeholder: ' + key)
            return
        if key.startswith('ArchiveDialogs.Day5.Day5_Q1_BridesResearch.Q_T.'):
            require(key not in delta, 'Modified archive test node: ' + key)
            return
        # These two values name other dialogue nodes, not lines of speech.
        if key in ('ArchiveDialogs.Day2.D2_Saburov.24171', 'ArchiveDialogs.Day2.D2_Saburov.31503'):
            require(key not in delta, 'Modified dialogue identifier: ' + key)
        else:
            require(key in delta, 'Missing archived dialogue: ' + key)
            if key.startswith('ArchiveDialogs.Hospitals.'):
                if value == '...':
                    require(delta[key] == '……', 'Modified hospital silence: ' + key)
                require(re.findall(r'\d+', value) == re.findall(r'\d+', delta[key]),
                        'Hospital number mismatch: ' + key)
            if key.startswith('ArchiveDialogs.NewArchive.Old_Intro.') and 'S-104' in value:
                require('S-104' in delta[key], 'Archive report number mismatch: ' + key)
            # Some archived letters and stage directions use plain delimiters rather than tags.
            markers = r'\*+|[\[\]]'
            require(re.findall(markers, value) == re.findall(markers, delta[key]),
                    'Archive marker mismatch: ' + key)
        return
    if key.startswith('Clouds.'):
        if key.startswith(('Clouds.CloudTest1.', 'Clouds.Day6.Day6_Q4_CathedralWorks.')) or key in (
                'Clouds.Day2.Day2_Q5_EveningExhumation.Day2_Q5_Cloud_Door.14939',
                'Clouds.Day3.Day3_Q1_AlarmBell.Day3_Q1_Cloud_Door.15430',
                'Clouds.Day3.Day3_Q2_Lump.Day3_Q2_Cloud_Door.16666',
                'Clouds.Day4.Day4_Q1_ThreeSimons.Day4_Q1_Tag_AfterThirdDoor.26276',
                'Clouds.Day4.Day4_Q3_MortusEquipment.Day4_Q3_Cloud_Coffin.29658',
                'Clouds.Day4.Day4_Q_SloughDoorLock.Day4_Q_Tag_LockDoor.21569',
                'Clouds.Day6.Day6_Q3_PanicChase.Day6_Q3_Cloud_Inscription1.1033'):
            require(key not in delta, 'Modified observation test or note: ' + key)
            return
        if value == 'Не будет в демке':
            require(key not in delta, 'Modified demo note: ' + key)
        else:
            require(key in delta, 'Missing legacy observation: ' + key)
        return
    if key.startswith('Dialogs2.MindPalace.') and re.fullmatch(r'\d+(?:\.\d+)*', value):
        require(key not in delta, 'Modified numeric node: ' + key)
        return
    if key == 'Clouds2.Hospital.old.Aristarh.Cloud_Piano.25618':
        require(key not in delta, 'Modified piano number sequence: ' + key)
        return
    # The two unfinished speaker prompts are not player dialogue.
    if key in ('Dialogs2.Days.Day12.Day12_Q16_VisitingPolyhedron.Day12_Q16_Seraphima_Polyhedron.31599',
               'Dialogs2.Days.Day12.Day12_Q16_VisitingPolyhedron.Day12_Q16_Seraphima_Polyhedron.53599'):
        require(key not in delta, 'Modified dialogue placeholder: ' + key)
        return
    # Build 26404273 is pinned by the source hash. All remaining nonempty
    # dialogue-table rows (including weather projections) require a delta.
    require(key in delta, 'Missing dialogue or observation: ' + key)

story_counts = {'Kin': 0, 'Kindred': 0, 'shelter': 0, 'observer': 0}
pending = []
for table in ('English', 'English_Dialogs', 'English_Subtitles'):
    file = Path(__file__).resolve().parents[1] / 'translations' / (table + '.tsv')
    header, *rows = file.read_text(encoding='utf-8').splitlines()
    source_hash, target_hash = header.split('\t')
    raw = (loc / (table + '.txt')).read_bytes()
    require(sha(raw) == source_hash, 'Expected unmodified source: ' + table)
    delta = {}
    for row in rows:
        key, value = row.split('\t')
        require(key not in delta and value.strip(), 'Duplicate or empty: ' + key)
        delta[key] = value
    if table == 'English':
        check_recipe_names(delta)
    if table == 'English_Dialogs':
        dialogue_labels = delta.copy()
        # Parallel archive branches share speaker and line IDs. Check both
        # sets for omissions below; flag one-sided edits here before merging.
        for key, text in delta.items():
            if key.startswith(('ArchiveDialogs.Day5.Day5_Visitors.',
                               'ArchiveDialogs.Day6.Day6_Visitors.')):
                other = 'ArchiveDialogs.NewArchive.' + key.split('.', 2)[2]
                if other in delta:
                    require(text == delta[other], 'Inconsistent visitor dialogue: ' + key)
            if key.startswith('ArchiveDialogs.Hospitals.Hospital_Orderly_Day6.'):
                other = key.replace('Hospital_Orderly_Day6.', 'Hospital_Orderly_-_(1).')
                if other in delta:
                    require(text == delta[other], 'Inconsistent orderly dialogue: ' + key)
            if key.startswith('ArchiveDialogs.Test.TestExport.'):
                other = 'Dialogs2.Citizens.Citizens_Man_AndreyDead.' + key.rsplit('.', 1)[1]
                if other in delta:
                    require(text == delta[other], 'Inconsistent tavern dialogue: ' + key)
    n_cues = n_parts = 0
    subtitle_keys = set()
    player_lines = {}
    speakers = {}
    monologues = []
    inspector = {}
    speaker_count = 0
    lines = raw.decode('utf-8-sig').split('\r\n')
    if table == 'English':
        dossiers = []
        check_place_names(lines, delta)
        base_labels = delta.copy()
    for i, line in enumerate(lines):
        if not line:
            continue
        key, value = line[1:].split('} ', 1)
        check_coverage(table, key, value, delta)
        if table == 'English' and key.startswith('UI.CharacterWindow.Tooltips.') and value.strip():
            dossiers.append((key, value))
        if table == 'English_Subtitles':
            if key == laska_key:
                subtitle_keys.add(key)
            elif value.strip() in ('', '<empty>'):
                require(key not in delta, 'Modified subtitle placeholder: ' + key)
            else:
                require(key in delta, 'Missing subtitle: ' + key)
                subtitle_keys.add(key)
        if key in delta:
            zh = delta.pop(key)
            # These are editorial notes, not formatting tags. Require their exact translations.
            if key == 'Note.Day10_Q15_BullFellIntoTheStillwater.Day10_Q15_EngineerDiary.Description':
                value = value.replace('<crossed out>', '<已划去>').replace('<the diary entries cut off here>', '<日记到此中断>')
            # The Russian balance tutorial carries this specific binding.
            if table == 'English' and key == balance_key and value == '':
                value = '<InputActions/Weapon/Tags>'
            if table == 'English':
                value = expected_actions(key, value)
            require(controls.findall(value) == controls.findall(zh), 'Control mismatch: ' + key)
            if '<split=' in value:
                require(segments(value) == segments(zh), 'Subtitle segment mismatch: ' + key)
            if ' --> ' in value or key.startswith('Videos.'):
                require(cues(value) == cues(zh), 'Cue mismatch: ' + key)
            require(zh != value, 'Untranslated row: ' + key)
            require(zh == zh.strip() and not re.search(r'[\x00-\x1f\x7f-\x9f\u200b-\u200f\ufeff\ufffd]', zh),
                    'Unexpected whitespace or invisible character: ' + key)
            if table == 'English':
                check_prompt(key, value, zh)
            if table == 'English_Subtitles':
                if '.Characters.Inspector' in key:
                    inspector[key] = zh
                if '.Theater.' in key:
                    speaker_count += check_speakers(key, value, zh, speakers)
                if key.startswith('Voiceover.Russian.Player.Mind_Reactions.'):
                    player_lines[key] = zh
                check_grief_voice(key, zh)
                check_blok_voice(key, zh)
                timed, bounded = check_readability(key, zh)
                n_cues += timed
                n_parts += bounded
            check_story_terms(key, value, zh, story_counts)
            check_wordplay(key, value, zh)
            if table == 'English_Subtitles' and '.Characters.' in key and '.Theater.' in key:
                monologues.append((key, zh))
            lines[i] = '{' + key + '} ' + zh
    if table == 'English_Subtitles':
        check_inspector(inspector)
        check_monologues(monologues)
        check_player_takes(player_lines)
        require((speaker_count, len(speakers)) == (195, 38), 'Unexpected theatre labels')
        print('Theatre speaker labels:', speaker_count, 'distinct:', len(speakers))
        require((n_cues, n_parts) == (494, 129), 'Unexpected timed subtitle count')
        print('Readability checked:', n_cues, 'cues and', n_parts, 'bounded split segments')
        require(len(subtitle_keys) == 5038, 'Unexpected subtitle coverage')
        print('Subtitle keys covered (5037 original lines + 1 Russian take):', len(subtitle_keys))
    require(not delta, 'Missing keys: ' + ', '.join(delta))
    if table == 'English':
        check_dossiers(dossiers, base_labels)
        check_action_labels(base_labels)
        for key, value in [('UI.ControlsInfo.SelectDialog', '确认回答'),
                           ('UI.ControlsInfo.DialogNavigation', '选择回答'),
                           ('UI.Menu.BottomButtons.CloseTutorial', '继续')]:
            require(base_labels[key] == value, 'Conversation hint mismatch: ' + key)
        for key, phrase in [('UI.ControlsInfo.SettingsSetBindingsToDefault', '恢复全部默认按键'),
                            ('UI.Menu.Settings.OtherHint.ThoughtButtonsEnabled', '使用手柄时始终显示'),
                            ('Notifications.Tutorial.ConcentrationMode.Notification_EnableVision.Description', '按住 <InputActions/Weapon/Tags>')]:
            require(phrase in base_labels[key], 'Settings hint mismatch: ' + key)
        check_casebook(base_labels)
        check_travel(base_labels)
        check_command_labels(base_labels)
        check_decrees(base_labels)
        check_inventory(base_labels)
        check_barter(base_labels)
        check_profiles(base_labels)
        check_wheel(base_labels)
        check_samples(base_labels)
        check_recipe_effects(base_labels)
        check_lookup_labels(base_labels)
        require(len(rows) == 7521 and len(extra_base) == 18 and len(lookup_sources) == 24, 'Unexpected base count')
        add_lookups(lines, base_labels, file.with_name('lookups.map'))
        print('Base: 7479 nonempty translations, 18 Russian-backed UI fields and 24 Russian-backed lookup sources')
    if table == 'English_Dialogs':
        check_observer_echoes(dialogue_labels)
        check_trade_dialogue(dialogue_labels)
        check_clock_dialogue(dialogue_labels)
        check_patrol(dialogue_labels)
        require(len(rows) == 49704, 'Unexpected translated dialogue count')
        print('Dialogue keys covered: 49704 (418 nonempty originals retained)')
    actual = sha('\r\n'.join(lines).encode('utf-8-sig'))
    if table == 'English_Subtitles':
        alt_file = file.with_name('video-ru.sha256')
        alt_hash = russian_video_hash(lines)
        if args.update:
            pending.append((alt_file, (alt_hash + '\n').encode('ascii')))
        else:
            require(alt_file.read_text('ascii').strip() == alt_hash, 'Russian video output mismatch')
        print('Russian video timing (2 clips):', alt_hash)
    if args.update:
        pending.append((file, ('\n'.join([source_hash + '\t' + actual] + rows) + '\n').encode('utf-8')))
    else:
        require(actual == target_hash, 'Output mismatch: ' + table)
    print(table, len(rows), actual)

require(story_counts == {'Kin': 180, 'Kindred': 15, 'shelter': 33, 'observer': 24}, 'Unexpected story term coverage')
print('Story terms (keys):', story_counts)

# Do not change any headers if a later table fails validation.
for file, content in pending:
    if not file.exists() or content != file.read_bytes():
        file.write_bytes(content)
