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

def check_coverage(table, key, value, delta):
    # Reject omissions even under --update: recalculating a hash must not
    # legitimize accidentally dropping a completed group from a TSV.
    if not value.strip():
        require(key not in delta, 'Modified blank: ' + key)
        return
    if table == 'English' and key.startswith('UI.ControlsInfo.'):
        require(re.search('[一-龥]', delta.get(key, '')), 'Missing Chinese control: ' + key)
    if table == 'English' and key.startswith(('Minds2.', 'QuestMarkers.', 'Note.',
                                               'ArchiveMinds.', 'ArchiveMarkers.', 'ArchiveDialogs.')):
        require(key in delta, 'Missing task, marker or note: ' + key)
    if table in ('English', 'English_Dialogs') and key.startswith('Prologue.'):
        require(key in delta, 'Missing prologue text: ' + key)
    if table != 'English_Dialogs':
        return
    if key.startswith('Dialogs2.MindPalace.') and re.fullmatch(r'\d+(?:\.\d+)*', value):
        require(key not in delta, 'Modified numeric node: ' + key)
        return
    if key == 'Clouds2.Hospital.old.Aristarh.Cloud_Piano.25618':
        require(key not in delta, 'Modified piano number sequence: ' + key)
        return
    if key.startswith(('Dialogs2.Citizens.', 'Dialogs2.Technical.', 'Dialogs2.MindPalace.',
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
