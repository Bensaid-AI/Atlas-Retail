"""Build a source-only submission ZIP, excluding academic report and presentation."""
from pathlib import Path
import argparse
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ('src', 'dashboard', 'scripts', 'tests', 'docs', '.streamlit')
ROOT_FILES = ('README.md', 'SETUP.md', 'requirements.txt', 'pyproject.toml',
              '.env.example', '.gitignore')
EVIDENCE_FILES = ('reports/benchmark_results.json', 'reports/acceptance_results.json')
SOURCE_SUFFIXES = {'.py', '.md', '.css', '.svg', '.toml', '.json'}


def build(destination: Path) -> Path:
    """Package explicit source types and verify archive integrity without Git writes."""
    paths = [ROOT / name for name in ROOT_FILES]
    for folder in SOURCE_DIRS:
        paths.extend(p for p in (ROOT / folder).rglob('*')
                     if p.is_file() and p.suffix in SOURCE_SUFFIXES
                     and not any(part.startswith('.') or part == '__pycache__'
                                 or part.endswith('.egg-info')
                                 for part in p.relative_to(ROOT / folder).parts))
    paths.extend(ROOT / name for name in EVIDENCE_FILES if (ROOT / name).is_file())
    paths = sorted(set(paths))
    manifest = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in paths}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            archive.write(path, 'Atlas-Retail/' + path.relative_to(ROOT).as_posix())
        archive.writestr('Atlas-Retail/SUBMISSION_MANIFEST.json', json.dumps(manifest, indent=2))
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        for name, digest in manifest.items():
            assert hashlib.sha256(archive.read('Atlas-Retail/' + name)).hexdigest() == digest
    print(json.dumps({'archive': str(destination.resolve()), 'source_files': len(paths),
                      'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}, indent=2))
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'dist/Atlas-Retail-source.zip')
    build(parser.parse_args().output)
