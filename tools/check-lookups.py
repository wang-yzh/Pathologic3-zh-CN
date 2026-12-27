"""Read-only build 26404273 lookup audit. No game assets are written or exported."""
import argparse
import hashlib
import mmap
from pathlib import Path
import struct


RESOURCE_HASH = 'fffa73427dafec3c96bd9e31b380985c88ca3e2390b826740d52016a72e0712f'
DEFINITIONS = {
    'NotificationDefinition': (10495, 13048, 13610, 19131, 20110),
    'NoteDefinition': (8768, 13611),
    'MindDefinition': (6295, 9763, 10718, 12375, 15203, 20910),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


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
                for field in ('Name', 'Description'):
                    # The original FirstState hint has a body but no translated title.
                    if pid == 10495 and field == 'Name':
                        continue
                    begin, end = '<' + field + '>{', '}</' + field + '>'
                    key = data.partition(begin)[2].partition(end)[0]
                    suffix = '.' + name[:-4] + '.' + field
                    require(key.endswith(suffix) and key not in keys, 'Invalid or duplicate field')
                    keys[key] = suffix
    return keys


def audit(data, keys):
    root = Path(__file__).resolve().parents[1] / 'translations'
    pairs = [row.split('\t') for row in (root / 'lookups.map').read_text('ascii').splitlines()]
    require(len(pairs) == len(keys) == 25 and dict(pairs).keys() == keys.keys(), 'Lookup set mismatch')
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
        require([key for key in labels if key.endswith(keys[dst])] == [src], 'Ambiguous translation: ' + dst)
        expected = labels[src] if digest == patched else None
        require(loaded.get('{' + dst + '}') == expected, 'Target mismatch: ' + dst)
        if digest == patched:
            require(loaded.get('{' + src + '}') == expected, 'Donor mismatch: ' + src)
    print('Checked 25 lookup keys against 13 game definitions:',
          'all mapped to matching Chinese values' if digest == patched else 'absent in original as expected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    directory = parser.parse_args().game / 'Pathologic3_Data'
    audit(directory, definition_keys(directory / 'resources.assets'))
