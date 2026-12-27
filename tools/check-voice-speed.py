"""Estimate subtitle density against local voice clips (Steam 26404273 only).

Optional, read-only companion to validate.py. Clip duration is a proxy, not
an observed on-screen interval. Never saves or decodes any audio or animation.
"""
import argparse
import hashlib
import mmap
import re
import struct
import unicodedata
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path


# Neither the installer nor the checker changes any of these four files.
FILES = {
    'globalgamemanagers': 'da469a05570890e7784f3cb219519c50986cd91e8c7ccf47d3bfd5a43445e850',
    'resources.assets': 'fffa73427dafec3c96bd9e31b380985c88ca3e2390b826740d52016a72e0712f',
    'StreamingAssets/Voiceover_EN.bank': '2ae95398ba658ed1f86604a7f5d44a730c630f8e72883c0bc940c49cf7440c3d',
    'StreamingAssets/Voiceover_RU.bank': '78050b36efe8e26ce5986c696bf2bc3efa120f251859866d680274654c79930b',
}


@contextmanager
def verified(data, name):
    with (data / name).open('rb') as stream:
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as buf:
            if hashlib.sha256(buf).hexdigest() != FILES[name]:
                raise ValueError('Expected original Steam 26404273 file: ' + name)
            yield buf


def uint(buf, pos):
    return struct.unpack_from('<I', buf, pos)[0]


def string(buf, pos):
    start = pos + 4
    end = start + uint(buf, pos)
    return buf[start:end].decode('utf-8').casefold(), (end + 3) & ~3


def annotations(data):
    result = {}
    with verified(data, 'globalgamemanagers') as index, verified(data, 'resources.assets') as assets:
        # These offsets and type IDs only apply to the pinned Unity files above.
        data_offset, = struct.unpack_from('>Q', assets, 32)
        pos = 436304  # ResourceManager path table
        count = uint(index, pos)
        pos += 4
        for _ in range(count):
            path, pos = string(index, pos)
            file_id, pid = struct.unpack_from('<iq', index, pos)
            pos += 12
            if not path.startswith('voiceover/') or not path.endswith('.anno'):
                continue
            obj, offset, length, kind = struct.unpack_from('<QQII', assets, 34052 + 24 * pid)
            if (file_id, obj, kind) != (4, pid, 5):
                raise ValueError('Unexpected voice annotation reference')
            start = data_offset + offset
            name, size_pos = string(assets, start)
            size = uint(assets, size_pos)
            if size_pos + 4 + size > start + length or not name.endswith('.anno'):
                raise ValueError('Unexpected annotation size or name')
            key = path[:-5].replace('/', '.') + '.name'
            if key in result:
                raise ValueError('Duplicate annotation path')
            result[key] = (name[:-5], size)
    return result


def clip_lengths(data, language):
    samples = defaultdict(list)
    with verified(data, 'StreamingAssets/Voiceover_' + language + '.bank') as bank:
        base = bank.find(b'FSB5', 0, 1050000)
        if base < 0:
            raise ValueError('Missing sample table')
        version, count, headers, names, audio = struct.unpack_from('<5I', bank, base + 4)
        pos = base + 60
        table = pos + headers
        if version != 1 or table + names + audio != len(bank):
            raise ValueError('Unexpected sample table layout')
        for i in range(count):
            start = table + uint(bank, table + 4 * i)
            end = bank.find(b'\0', start, table + names)
            if end <= start:
                raise ValueError('Invalid sample name')
            name = bank[start:end].decode('utf-8').casefold()
            flags, = struct.unpack_from('<Q', bank, pos)
            pos += 8
            # All clips in these banks use rate index 9, with no rate override.
            if (flags >> 1) & 15 != 9:
                raise ValueError('Unexpected sample rate')
            samples[name].append((flags >> 34) / 48000)
            more = flags & 1
            while more:
                block = uint(bank, pos)
                if block >> 25 not in (11, 13):
                    raise ValueError('Unexpected sample metadata')
                pos += 4 + ((block >> 1) & 0xffffff)
                more = block & 1
        if pos != table:
            raise ValueError('Unexpected sample header length')
    # Duplicate names cannot identify a particular recording.
    return {name: times[0] for name, times in samples.items() if len(times) == 1}


def match(key, paths, clips):
    folded = key.casefold()
    if folded not in paths:
        return None
    name, size = paths[folded]
    # Match the entire name including internal dots, not just its last token.
    if not folded.endswith('.' + name + '.name') or name not in clips:
        return None
    duration = clips[name]
    # Empirical filter for this build: 15 bytes per pose at about 30 Hz.
    # Use this only to reject uncertain matches, never to set a clip duration.
    if not size or size % 15 or abs(size / 450 - duration) > 0.100:
        return None
    return name, duration


def density(text, duration):
    # Only the final unbounded interval; validate.py checks earlier segments.
    parts = re.split(r'<split=([0-9.]+)>', text)
    start = float(parts[-2]) if len(parts) > 1 else 0
    plain = re.sub(r'<[^>]+>', '', parts[-1])
    width = sum(1 if unicodedata.east_asian_width(c) in 'FWA' else 0.5 for c in plain)
    return width / (duration - start) if duration > start else float('inf')


def player_durations(language, translations, clips):
    # No lip annotation: require a unique name in both the language's
    # subtitle table and its bank. Do not infer matches from numeric IDs.
    prefix = 'Voiceover.' + language + '.'
    keys = [k for k in translations if k.startswith(prefix)]
    suffixes = Counter()
    for key in keys:
        parts = key.casefold().split('.')
        for i in range(2, len(parts) - 1):
            suffixes['.'.join(parts[i:])] += 1
    durations = {}
    for key in keys:
        if not key.startswith(prefix + 'Player.'):
            continue
        path = key[len(prefix + 'Player.'):]
        if re.fullmatch(r'Suicide\.[A-Za-z0-9_-]+(?:\.\d+)*\.Name', path):
            name = path[len('Suicide.'):-5].casefold()
        elif re.fullmatch(r'Mind_Reactions\.(?:[^.]+\.)+[A-Za-z0-9_-]+\.Name', path):
            name = path.split('.')[-2].casefold()
        else:
            raise ValueError('Unexpected player path: ' + key)
        if suffixes[name + '.name'] != 1 or name not in clips:
            raise ValueError('Missing or ambiguous player clip: ' + key)
        durations[key] = clips[name]
    return durations


def check(data, translations):
    paths = annotations(data)
    over = []
    for language, bank, expected in [('English', 'EN', (1204, 1159)), ('Russian', 'RU', (1248, 1229))]:
        clips = clip_lengths(data, bank)
        names = set()
        matched = 0
        for key, text in translations.items():
            if not key.startswith('Voiceover.' + language + '.Characters.'):
                continue
            hit = match(key, paths, clips)
            if hit is None:
                continue
            name, duration = hit
            matched += 1
            names.add(name)
            speed = density(text, duration)
            if speed > 8 + 1e-6:
                over.append((key, speed))
        if (matched, len(names)) != expected:
            raise ValueError('Unexpected match count for ' + language)
        print(language, 'matched keys:', matched, 'distinct clips:', len(names))
        player = player_durations(language, translations, clips)
        if len(player) != {'English': 183, 'Russian': 534}[language]:
            raise ValueError('Unexpected player count for ' + language)
        print(language, 'player keys (unique name only, no lip annotation):', len(player))
        for key, duration in player.items():
            speed = density(translations[key], duration)
            if speed > 8 + 1e-6:
                over.append((key, speed))
    for key, speed in over:
        print(f'{speed:.2f} units/s: {key}')
    print('Over 8 units/s:', len(over), '(estimate only; not runtime timing)')
    return over


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    data_dir = parser.parse_args().game / 'Pathologic3_Data'
    file = Path(__file__).resolve().parents[1] / 'translations' / 'English_Subtitles.tsv'
    rows = file.read_text(encoding='utf-8').splitlines()[1:]
    lines = dict(row.split('\t') for row in rows)
    if len(lines) != len(rows):
        raise ValueError('Duplicate translation key')
    raise SystemExit(1 if check(data_dir, lines) else 0)
