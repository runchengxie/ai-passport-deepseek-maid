"""Compare isolated whale and subtitle workloads with pinned real LVGL on the host."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lvgl', type=Path, required=True)
    p.add_argument('--library-dir', type=Path, required=True)
    p.add_argument('--stubs', type=Path, required=True)
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--output-dir', type=Path, required=True)
    a = p.parse_args()
    repo = Path(__file__).resolve().parents[1]
    output = a.output_dir.resolve()
    if output == repo or repo in output.parents:
        raise ValueError('Generated results must be outside the repository')
    output.mkdir(parents=True, exist_ok=False)
    library = a.library_dir / 'liblvgl.a'
    config = a.library_dir / 'lv_conf.h'
    prior = json.loads((a.library_dir / 'report.json').read_text())
    if hashlib.sha256(config.read_bytes()).hexdigest() != prior['config_sha256']:
        raise ValueError('LVGL configuration drift')
    digest = hashlib.sha256()
    for path in [*sorted((a.lvgl/'src').rglob('*.c')), *sorted((a.lvgl/'src').rglob('*.h')), a.lvgl/'lvgl.h', a.lvgl/'lv_version.h']:
        digest.update(str(path.relative_to(a.lvgl)).encode() + b'\0' + path.read_bytes())
    if digest.hexdigest() != prior['vendor_tree_sha256']:
        raise ValueError('LVGL source drift')
    source = Path(__file__).with_suffix('.cc')
    binary = output / 'probe'
    subprocess.run(['g++', '-std=c++17', '-O2', '-Wall', '-Wextra', '-Werror',
                    f'-DLV_CONF_PATH="{config.resolve()}"', '-I', str(a.lvgl),
                    '-I', str(a.stubs), '-I', str(repo/'firmware/main/local_terminal'),
                    str(source), str(library), '-lm', '-o', str(binary)], check=True)
    trials = []
    for _ in range(3):
        run = subprocess.run([str(binary), str(a.pack)], check=True, capture_output=True, text=True)
        trials.append(json.loads(run.stdout))
    report = {'scope': 'Host-only isolated workloads: actual CompanionFrames and LVGL, 4-row synchronous flush, ASCII fixture and no SPI/audio/RTOS. Host timings cannot establish ESP32 CPU savings or battery life. Nearest sampling changes visual quality. No firmware changes.',
              'trials': trials, 'sha256': {str(path.name): hashlib.sha256(path.read_bytes()).hexdigest() for path in (source, Path(__file__), library, config, a.pack, repo/'firmware/main/local_terminal/companion_frames.h', a.stubs/'esp_partition.h')}}
    (output/'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
