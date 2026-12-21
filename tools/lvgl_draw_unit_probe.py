"""Opt-in actual-LVGL synchronous draw-unit experiment, never production enabled."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import re
import time

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lvgl', type=Path, required=True)
    parser.add_argument('--library-dir', type=Path, required=True,
                        help='output of lvgl_custom_draw_probe.py (actual source library and config)')
    parser.add_argument('--pack', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    repo = Path(__file__).resolve().parents[1]
    base = json.loads((args.library_dir / 'report.json').read_text())
    config = args.library_dir.resolve() / 'lv_conf.h'
    if hashlib.sha256(config.read_bytes()).hexdigest() != base['config_sha256']:
        raise ValueError('library experiment config changed')
    manifest=repo / 'firmware/main/local_terminal/bounded_whale_pin.cmake'
    for relative,expected in re.findall(r'bounded_whale_check\("([^"\n]+)" "([a-f0-9]{64})"\)',manifest.read_text()):
        if hashlib.sha256((args.lvgl/relative).read_bytes()).hexdigest()!=expected:
            raise ValueError(f'pinned LVGL source drift: {relative}')
    files=[*sorted((args.lvgl/'src').rglob('*.c')),*sorted((args.lvgl/'src').rglob('*.h')),args.lvgl/'lvgl.h',args.lvgl/'lv_version.h']
    digest=hashlib.sha256()
    for path in files:
        digest.update(str(path.relative_to(args.lvgl)).encode()+b'\0'+path.read_bytes())
    if digest.hexdigest()!=base['vendor_tree_sha256']:
        raise ValueError('vendor source differs from linked library experiment')
    template = Path(__file__).with_suffix('.cc').read_text()
    source = template
    generated = args.output_dir / 'probe.generated.cc'
    generated.write_text(source)
    binary = args.output_dir / 'probe'
    flags=['-std=c++17','-O2',f'-DLV_CONF_PATH="{config}"','-I',str(args.lvgl),
           '-I',str(repo / 'firmware/main/local_terminal')]
    adapter=repo / 'firmware/main/local_terminal/bounded_whale_draw.cc'
    obj=args.output_dir / 'adapter.o'
    subprocess.run(['g++',*flags,'-DCONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT=1',
                    '-fno-exceptions','-fno-rtti','-fstack-usage','-Wall','-Wextra','-Werror',
                    '-c',str(adapter),'-o',str(obj)],check=True)
    library=args.library_dir / 'liblvgl.a'
    subprocess.run(['g++',*flags,'-DCONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT=1',
                    str(generated),str(obj),str(library),'-Wl,--wrap=lv_malloc_zeroed','-lm','-o',str(binary)],check=True)
    started=time.perf_counter()
    result = subprocess.run([str(binary), str(args.pack)], check=True, capture_output=True, text=True)
    report = json.loads(result.stdout)
    report['host_scene_matrix_seconds']=time.perf_counter()-started
    report.update(scope='Host actual-LVGL OS_NONE synchronous proprietary-format draw unit. Original96x112 scale384 kernel and native image geometry, real RGB565 blend. No production activation or target claim.',
                  generated_source_sha256=hashlib.sha256(source.encode()).hexdigest(),
                  template_sha256=hashlib.sha256(Path(__file__).with_suffix('.cc').read_bytes()).hexdigest(),
                  runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  adapter_sources_sha256={str(path.relative_to(repo)):hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in (adapter,repo/'firmware/main/local_terminal/bounded_whale_draw.h',
                                 repo/'firmware/main/local_terminal/frame_sample_cache.h',
                                 repo/'firmware/main/local_terminal/frame_rle_stream.h',
                                 repo/'firmware/main/local_terminal/companion_frames.h',
                                 repo/'firmware/main/local_terminal/companion_scene.h',manifest)},
                  pack_sha256=hashlib.sha256(args.pack.read_bytes()).hexdigest(),
                  linked_library_sha256=hashlib.sha256((args.library_dir / 'liblvgl.a').read_bytes()).hexdigest(),
                  library_report=base)
    stubs=args.output_dir / 'stubs'
    stubs.mkdir()
    (stubs/'esp_heap_caps.h').write_text("""#pragma once
#include <cstdlib>
#include <cstddef>
#define MALLOC_CAP_8BIT 1
extern size_t source_allocations,source_frees;
inline void* heap_caps_malloc(size_t n,int){if(n==32256)++source_allocations;return malloc(n);}
inline void heap_caps_free(void* p){if(p)++source_frees;free(p);}
""")
    (stubs/'esp_log.h').write_text('#pragma once\n#define ESP_LOGI(...) ((void)0)\n#define ESP_LOGW(...) ((void)0)\n')
    (stubs/'esp_partition.h').write_text("""#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>
#define ESP_OK 0
#define ESP_PARTITION_TYPE_DATA 1
#define ESP_PARTITION_SUBTYPE_ANY 0xff
struct esp_partition_t{size_t size;};
extern std::vector<uint8_t> flash;
inline const esp_partition_t* esp_partition_find_first(int,int,const char*){static esp_partition_t p{0x4a0000};return &p;}
inline int esp_partition_read(const esp_partition_t*,size_t at,void* out,size_t n){if(at>flash.size()||n>flash.size()-at)return -1;memcpy(out,flash.data()+at,n);return ESP_OK;}
""")
    local_display = (repo/'firmware/main/local_terminal/local_display.h').read_text()
    start = local_display.index('    void InitializeCompanion()')
    brace = local_display.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (local_display[end] == '{') - (local_display[end] == '}')
        end += 1
    initializer = local_display[start:end].replace('void InitializeCompanion()',
        'void LocalDisplayInitProbe::InitializeCompanion()', 1)
    (args.output_dir/'local_display_init.inc').write_text(initializer)
    report['local_display_initializer_sha256'] = hashlib.sha256(initializer.encode()).hexdigest()
    scene=Path(__file__).with_name('lvgl_companion_scene_probe.cc')
    scenes={}
    for enabled in (0,1):
        scene_binary=args.output_dir / f'scene-{enabled}'
        scene_pixels=args.output_dir / f'scene-{enabled}.rgb565'
        subprocess.run(['g++',*flags,'-I',str(stubs),f'-DCONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT={enabled}',
                        '-I',str(args.output_dir),str(scene),*([str(obj)] if enabled else []),str(library),'-lm','-o',str(scene_binary)],check=True)
        result=subprocess.run([str(scene_binary),str(args.pack),str(scene_pixels)],check=True,capture_output=True,text=True)
        scenes[str(enabled)]=json.loads(result.stdout)
    if (args.output_dir/'scene-0.rgb565').read_bytes()!=(args.output_dir/'scene-1.rgb565').read_bytes():
        raise ValueError('actual CompanionScene default and opt-in pixels differ')
    report['actual_scene_pixels_equal']=True
    report['actual_scene_allocations']=scenes
    report['scene_probe_sha256']=hashlib.sha256(scene.read_bytes()).hexdigest()
    report['host_stack_usage_file']='adapter.su (compiler static estimates, not target high-water marks)'
    (args.output_dir / 'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
