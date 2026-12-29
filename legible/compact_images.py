#!/usr/bin/env python3
"""Keep the PNGs of src/static/ in their smallest lossless form, so that a build does not work it out again.

    python3 -B legible/compact_images.py            # compact the new PNGs and record them
    python3 -B legible/compact_images.py --check    # only say which ones are missing (exit 1 if any)

Finding the best PNG filters takes several seconds per 1200x630 image (images.py is pure Python), and a site with a
social card per page would pay it in every build. This command does it once: it rewrites each PNG with the result of
`images.optimize_png` (the same pixels) and records its SHA-256 in src/data/compact-images.json. The build copies a
recorded file as it is. A PNG that is new or has changed is not in the record: the build optimises it as always.
"""
import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True

import images
from common import read_text, write_text

RECORD = Path('src') / 'data' / 'compact-images.json'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_record(root):
    """The SHA-256 of the PNGs already compacted; empty without the file or when it cannot be read (the build then
    optimises everything, which is slower but gives the same result)."""
    try:
        record = json.loads(read_text(Path(root) / RECORD))
    except (OSError, ValueError):
        return frozenset()
    return frozenset(v for v in record.values() if isinstance(v, str)) if isinstance(record, dict) else frozenset()


def _pngs(root):
    """The PNG files of src/static/, in order. A symbolic link is left alone: the build rejects it."""
    return [p for p in sorted((Path(root) / 'src' / 'static').rglob('*'))
            if p.suffix.lower() == '.png' and p.is_file() and not p.is_symlink()]


def _compact(path):
    """(path, compacted bytes) of one PNG; the file is not written here."""
    try:
        return path, images.optimize_bytes(path.read_bytes(), path.suffix)[0]
    except images.ImageOptimizationError as exc:
        raise images.ImageOptimizationError(f'{path.name}: {exc}') from exc


def pending(root):
    """The PNGs of src/static/ that are not in the record."""
    known = load_record(root)
    return [p for p in _pngs(root) if digest(p.read_bytes()) not in known]


def compact(root):
    """Compact the pending PNGs in place and rewrite the record. Returns [(path, bytes before, bytes after)]."""
    root = Path(root)
    todo = pending(root)
    done = []
    if todo:
        with ProcessPoolExecutor() as pool:
            for path, data in pool.map(_compact, todo):
                done.append((path, path.stat().st_size, len(data)))
                path.write_bytes(data)
    static = root / 'src' / 'static'
    record = {p.relative_to(static).as_posix(): digest(p.read_bytes()) for p in _pngs(root)}
    write_text(root / RECORD, json.dumps(record, indent=2) + '\n')
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(description='Compact the PNGs of src/static/ without loss and record them.')
    ap.add_argument('--check', action='store_true', help='change nothing; exit 1 if a PNG is not recorded')
    args = ap.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    if args.check:
        missing = pending(root)
        for path in missing:
            print(f'not recorded: {path.relative_to(root)}')
        return 1 if missing else 0
    try:
        done = compact(root)
    except images.ImageOptimizationError as exc:
        print(f'compact_images.py: {exc}', file=sys.stderr)
        return 1
    for path, before, after in done:
        print(f'{path.relative_to(root)}: {before:,} -> {after:,} bytes')
    print(f'{len(done)} PNG(s) compacted; record in {RECORD.as_posix()}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
