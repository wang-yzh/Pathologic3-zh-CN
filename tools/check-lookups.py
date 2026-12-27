"""Read-only build 26404273 lookup audit. No game assets are written or exported."""
import argparse
import hashlib
import mmap
from pathlib import Path
import struct
import re
from collections import Counter


RESOURCE_HASH = 'fffa73427dafec3c96bd9e31b380985c88ca3e2390b826740d52016a72e0712f'
MAP_HASH = '7bbedd264f7456c6dcb24667daad143a84d9f4d809506071bbe98b1c0605dc03'
DESCRIPTION_ONLY = (10495, 10368, 17146, 8700, 12455, 15583, 8179, 15021, 19601)
NAME_ONLY = (17993, 17883, 9765)  # No substitution for placeholder descriptions.
SPECIAL = {
    'Npcs.CapellasMaid.Name': 'Npcs.Maid.Name',
    'QuestMarkers.Days.Day5.Day5_Q3_TownDeath.Day5_Q3_Cape.Description':
        'ArchiveMinds.Old_New.Day5_Q3_TownDeath.Day5_Q3_MM_MariaWaiting.Description',
}
DEFINITIONS = {
    'NotificationDefinition': (10495, 13048, 13610, 19131, 20110),
    'NoteDefinition': (8768, 13611),
    'MindDefinition': (6295, 9763, 10718, 12375, 15203, 20910, 21124, 19353, 6564, 15491,
                       16115, 12141, 17993, 9803, 17987, 17883, 11686, 7138, 9765,
                       10368, 17146, 8700, 12455, 15583, 8179, 15021, 19601),
    'SceneDefinition': (20771,),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_pairs():
    path = Path(__file__).resolve().parents[1] / 'translations/lookups.map'
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == MAP_HASH, 'Unexpected lookup map')
    return [row.split('\t') for row in raw.decode('ascii').splitlines()]


def scene_keys(data):
    # MainGameV2 contains other fields too. Verify only the documented subset.
    tags = {'QuestMarkers.': 'Description', 'Npcs.': 'NpcName'}
    keys = {}
    for prefix, tag in tags.items():
        found = Counter(re.findall(r'<' + tag + r'>\{([\w.]+)\}</' + tag + '>', data))
        for key, _ in read_pairs():
            if key.startswith(prefix):
                count = 3 if key == 'Npcs.Diseased.Name' else 1
                require(found[key] == count, 'Unexpected scene reference: ' + key)
                keys[key] = '.' + '.'.join(key.split('.')[-2:])
    require(len(keys) == 10, 'Unexpected scene lookup count')
    return keys


def definition_keys(path):
    keys = {}
    with path.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        require(hashlib.sha256(buf).hexdigest() == RESOURCE_HASH, 'Expected Steam 26404273 resources.assets')
        base, = struct.unpack_from('>Q', buf, 32)
        for kind, ids in DEFINITIONS.items():
            for pid in ids:
                obj, offset, length, typ = struct.unpack_from('<QQII', buf, 34052 + 24 * pid)
                require((obj, typ) == (pid, 5), 'Unexpected TextAsset')
                start = base + offset
                name_size, = struct.unpack_from('<I', buf, start)
                name = buf[start + 4:start + 4 + name_size].decode('utf-8')
                size_at = start + 4 + ((name_size + 3) & ~3)
                size, = struct.unpack_from('<I', buf, size_at)
                require(name.endswith('.def') and size_at + 4 + size <= start + length, 'Invalid definition')
                data = buf[size_at + 4:size_at + 4 + size].decode('utf-8-sig')
                require(data.startswith('<Data type="' + kind + '">'), 'Unexpected definition type')
                if kind == 'SceneDefinition':
                    keys.update(scene_keys(data))
                    continue
                if pid in (16115, 12141, 17993, 11686, 7138, 9765):
                    name = name.replace('MM_', 'MM_Sick')
                for field in ('Name', 'Description'):
                    if (pid in DESCRIPTION_ONLY and field == 'Name') or (pid in NAME_ONLY and field == 'Description'):
                        continue
                    begin, end = '<' + field + '>{', '}</' + field + '>'
                    key = data.partition(begin)[2].partition(end)[0]
                    suffix = '.' + name[:-4] + '.' + field
                    require(key.endswith(suffix) and key not in keys, 'Invalid or duplicate field')
                    keys[key] = suffix
    return keys


def audit(data, keys):
    root = Path(__file__).resolve().parents[1] / 'translations'
    pairs = read_pairs()
    require(len(pairs) == len(keys) == 66 and dict(pairs).keys() == keys.keys(), 'Lookup set mismatch')
    header, *rows = (root / 'English.tsv').read_text('utf-8').splitlines()
    original, patched = header.split('\t')
    labels = dict(row.split('\t') for row in rows)
    raw = (data / 'StreamingAssets/Localizations/English.txt').read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    require(digest in (original, patched), 'Expected clean or matching patched English.txt')
    loaded = {}
    for row in raw.decode('utf-8-sig').split('\r\n'):
        if not row:
            continue
        key, space, value = row.partition(' ')
        require(space and key.startswith('{') and key.endswith('}') and key not in loaded, 'Bad localization row')
        loaded[key] = value
    for dst, src in pairs:
        if dst in SPECIAL:
            require(src == SPECIAL[dst] and src in labels, 'Wrong scene source: ' + dst)
        else:
            require([key for key in labels if key.endswith(keys[dst])] == [src], 'Ambiguous translation: ' + dst)
        expected = labels[src] if digest == patched else None
        require(loaded.get('{' + dst + '}') == expected, 'Target mismatch: ' + dst)
        if digest == patched:
            require(loaded.get('{' + src + '}') == expected, 'Donor mismatch: ' + src)
    print('Checked 66 lookup keys against 34 definitions and MainGameV2:',
          'all mapped to matching Chinese values' if digest == patched else 'absent in original as expected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    directory = parser.parse_args().game / 'Pathologic3_Data'
    audit(directory, definition_keys(directory / 'resources.assets'))
