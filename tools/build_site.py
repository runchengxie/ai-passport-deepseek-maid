"""Build the public demo in an explicit external snapshot; publish only static output."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import time
import urllib.error
import urllib.request

REPO = Path(__file__).resolve().parents[1]
ART_URL = 'https://raw.githubusercontent.com/PC2005-cloud/dsh-pet/33938a355f422525886c3facd883d7179c58ebf4/dsh-pet/assets/webm/%E5%BE%85%E6%9C%BA%E5%91%BC%E5%90%B8%E4%BC%91%E9%97%B2.webm'
ART_BLOB = 'fd64a428a2be1d3b4ff6cd7f9867dfe978ba0bbb'
ART_SIZE = 441437


def external(path):
    path = path.resolve()
    if path == REPO or REPO in path.parents:
        raise ValueError('Build work and output must be outside the source repository')
    return path


def fetch_art(path):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(ART_URL, timeout=30) as response:
                data = response.read(ART_SIZE + 1)
            break
        except urllib.error.HTTPError as error:
            if error.code != 429 and not 500 <= error.code < 600:
                raise
            if attempt == 2:
                raise
            retry_after = error.headers.get('Retry-After', '')
            delay = int(retry_after) if retry_after.isdigit() else 2 ** attempt
            if delay > 60:
                raise
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    digest = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
    if len(data) != ART_SIZE or digest != ART_BLOB:
        raise ValueError('Pinned artwork does not match its recorded Git blob')
    path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    work, output = external(args.work_dir), external(args.output_dir)
    if work == output or work in output.parents or output in work.parents:
        raise ValueError('Work and output directories must be separate')
    if work.exists() or output.exists():
        raise FileExistsError('Preserve existing build artifacts; choose fresh directories')
    source = REPO / 'site'
    work.mkdir(parents=True)
    for path in source.rglob('*'):
        if path.is_symlink():
            raise ValueError('Site source must not contain symlinks')
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        if any(part in ('node_modules', '.astro', 'dist', '.git') for part in relative.parts):
            continue
        if path.suffix not in ('.json', '.astro', '.ts', '.mjs', '.css', '.md', '.txt', '.svg'):
            raise ValueError(f'Unexpected site input: {relative}')
        target = work / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    if not (work / 'package-lock.json').is_file():
        raise ValueError('A committed npm lockfile is required')
    env = os.environ.copy()
    env.setdefault('NPM_CONFIG_CACHE', str(work.parent / 'npm-cache'))
    env['ASTRO_TELEMETRY_DISABLED'] = '1'
    subprocess.run(['npm', 'ci', '--no-audit', '--no-fund'], cwd=work, env=env, check=True)
    art = work / 'upstream-preview.webm'
    fetch_art(art)
    public = work / 'public'; public.mkdir(exist_ok=True)
    poster = public / 'whale-poster.png'
    first = work / 'first-frame.png'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-c:v', 'libvpx-vp9',
                    '-i', str(art), '-frames:v', '1', str(first)], check=True)
    bounds = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(first), '-vf',
                             'alphaextract,bbox=min_val=1', '-frames:v', '1', '-f', 'null', '-'],
                            check=True, capture_output=True, text=True)
    match = re.search(r'x1:(\d+) x2:(\d+) y1:(\d+) y2:(\d+) w:(\d+) h:(\d+)', bounds.stderr)
    if not match:
        raise ValueError('No visible transparent artwork bounds')
    x1, _, y1, _, width, height = map(int, match.groups())
    crop = f'crop={width}:{height}:{x1}:{y1},scale=160:176:force_original_aspect_ratio=decrease:flags=lanczos,pad=192:192:(ow-iw)/2:(oh-ih)/2:color=0x00000000'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-i', str(first),
                    '-frames:v', '1', '-vf', crop, str(poster)], check=True)
    animation = public / 'whale-idle.webp'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-c:v', 'libvpx-vp9',
                    '-i', str(art), '-vf', crop + ',fps=12', '-c:v', 'libwebp_anim',
                    '-quality', '75', '-loop', '0', str(animation)], check=True)
    for script in ('check', 'test', 'build'):
        subprocess.run(['npm', 'run', script], cwd=work, env=env, check=True)
    shutil.copytree(work / 'dist', output)
    report = {'source_art_git_blob': ART_BLOB, 'source_art_url': ART_URL,
              'poster_sha256': hashlib.sha256(poster.read_bytes()).hexdigest(),
              'package_lock_sha256': hashlib.sha256((work / 'package-lock.json').read_bytes()).hexdigest(),
              'output_files': sorted(str(p.relative_to(output)) for p in output.rglob('*') if p.is_file()),
              'live_api_called': False}
    (work / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Static demo built and checked; only the output directory is publishable.', flush=True)


if __name__ == '__main__':
    main()
