"""Validate translation deltas against the user's own unmodified Steam files."""
import argparse
import hashlib
import re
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

def check_coverage(table, key, value, delta):
    # Reject omissions even under --update: recalculating a hash must not
    # legitimize accidentally dropping a completed group from a TSV.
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
    if key.startswith(('ArchiveDialogs.Day2.', 'ArchiveDialogs.NewArchive.Day2_Visitors.',
                       'ArchiveDialogs.Day3.', 'ArchiveDialogs.NewArchive.Day3_',
                       'ArchiveDialogs.Day4.', 'ArchiveDialogs.NewArchive.Day4_',
                       'ArchiveDialogs.Day5.', 'ArchiveDialogs.NewArchive.Day5_',
                       'ArchiveDialogs.Day6.', 'ArchiveDialogs.NewArchive.Day6_',
                       'ArchiveDialogs.Hospitals.')):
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
            # Some archived letters and stage directions use plain delimiters rather than tags.
            markers = r'\*+|[\[\]]'
            require(re.findall(markers, value) == re.findall(markers, delta[key]),
                    'Archive marker mismatch: ' + key)
        return
    if key.startswith(('Clouds.Flavor.', 'Clouds.Metabolism.', 'Clouds.Old.')):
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
    if key.startswith(('Dialogs2.Days.', 'Dialogs2.Hospital.', 'Dialogs2.Eva.', 'Dialogs2.Shadows.',
                       'Dialogs2.Citizens.', 'Dialogs2.Technical.', 'Dialogs2.MindPalace.',
                       'Dialogs2.Decrees.', 'Clouds2.Decrees.',
                       'Clouds2.FlavorNew.', 'Clouds2.Characters.', 'Clouds2.Days.',
                       'Clouds2.Hospital.', 'Clouds2.Flavor.', 'Clouds2.GateTags.',
                       'Clouds2.Technical.', 'Clouds2.Tags_Note_Default.')):
        require(key in delta, 'Missing dialogue or observation: ' + key)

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
    if table == 'English_Dialogs':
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
    subtitle_keys = set()
    lines = raw.decode('utf-8-sig').split('\r\n')
    for i, line in enumerate(lines):
        if not line:
            continue
        key, value = line[1:].split('} ', 1)
        check_coverage(table, key, value, delta)
        if table == 'English_Subtitles':
            if value.strip() in ('', '<empty>'):
                require(key not in delta, 'Modified subtitle placeholder: ' + key)
            else:
                require(key in delta, 'Missing subtitle: ' + key)
                subtitle_keys.add(key)
        if key in delta:
            zh = delta.pop(key)
            # These are editorial notes, not formatting tags. Require their exact translations.
            if key == 'Note.Day10_Q15_BullFellIntoTheStillwater.Day10_Q15_EngineerDiary.Description':
                value = value.replace('<crossed out>', '<已划去>').replace('<the diary entries cut off here>', '<日记到此中断>')
            require(controls.findall(value) == controls.findall(zh), 'Control mismatch: ' + key)
            if '<split=' in value:
                require(segments(value) == segments(zh), 'Subtitle segment mismatch: ' + key)
            if ' --> ' in value or key.startswith('Videos.'):
                require(cues(value) == cues(zh), 'Cue mismatch: ' + key)
            lines[i] = '{' + key + '} ' + zh
    if table == 'English_Subtitles':
        print('Subtitle keys covered (excluding blanks and <empty>):', len(subtitle_keys))
    require(not delta, 'Missing keys: ' + ', '.join(delta))
    actual = sha('\r\n'.join(lines).encode('utf-8-sig'))
    if args.update:
        file.write_bytes(('\n'.join([source_hash + '\t' + actual] + rows) + '\n').encode('utf-8'))
    else:
        require(actual == target_hash, 'Output mismatch: ' + table)
    print(table, len(rows), actual)
