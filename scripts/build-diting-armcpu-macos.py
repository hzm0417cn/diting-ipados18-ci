#!/usr/bin/env python3
"""Compile the Diting PSCI/GICv3 CPU provider against the selected XNU headers."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from diting_native_inputs import build_env

DEVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEVICE / 'scripts'))
import diting_paths
DEFAULT_TREE = diting_paths.build_tree(name='Diting-iPadOS18-native')
DEVELOPER = diting_paths.developer_dir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', type=Path, default=DEFAULT_TREE,
                        help='XNU build tree whose exported kernel headers should be used')
    parser.add_argument('--skip-image-verification', action='store_true',
                        help='compatibility option; this builder does not hash or audit images')
    args = parser.parse_args()
    tree = args.tree.resolve()
    if platform.system() != 'Darwin' and platform.system() != 'Linux':
        raise SystemExit('This continuation uses the Intel macOS toolchain')
    out = tree / 'build/armcpu-link'
    out.mkdir(parents=True, exist_ok=True)
    source = DEVICE / 'drivers/ArmCpu/ArmCpu.cpp'
    framework = tree / '.cache/fakeroot/System/Library/Frameworks/Kernel.framework/Versions/A'
    if not (framework / 'PrivateHeaders/IOKit/IOPlatformExpert.h').exists():
        raise SystemExit('First build the native DITING kernel SDK')
    env = build_env()
    sdk = subprocess.check_output(['xcrun', '--sdk', 'iphoneos', '--show-sdk-path'], text=True, env=env).strip()
    target = os.environ.get("UNIXNU_ARMCPU_TARGET", "arm64-apple-ios18.0")
    darwin = os.environ.get('UNIXNU_XNU_DARWIN', '24.6.0').split('.')[0]
    obj = out / 'ArmCpu.o'
    command = ['xcrun', '--sdk', 'iphoneos', 'clang++', '-target', target,
        '-isysroot', sdk, '-mkernel', '-ffreestanding', '-fno-builtin', '-fno-exceptions',
        '-fno-rtti', '-fno-stack-check', '-std=gnu++17', '-fblocks', '-O2',
        '-DKERNEL=1', '-DKERNEL_PRIVATE=1', '-DXNU_KERNEL_PRIVATE=1',
        '-DARM64_BOARD_CONFIG_DITING=1', '-DDITING_DARWIN_MAJOR=' + darwin, '-Xclang', '-target-feature', '-Xclang', '+pan',
        '-I' + str(framework / 'PrivateHeaders'), '-I' + str(framework / 'Headers'),
        '-Wno-deprecated-declarations', '-c', str(source), '-o', str(obj)]
    print('ARMCPU command:', ' '.join(command), flush=True)
    print('ARMCPU DEVELOPER_DIR:', env.get('DEVELOPER_DIR'), 'SDKROOT:', env.get('SDKROOT'),
          'target:', target, 'sdk:', sdk, flush=True)
    result = subprocess.run(command, capture_output=True, text=True, env=env)
    (out / 'build.log').write_text(result.stdout + result.stderr)
    if result.returncode:
        raise SystemExit(result.stderr)
    # The kernel link refuses mixed platforms. Whatever SDK xcrun resolved, stamp
    # the object as iOS 18 before archiving so ld sees one platform everywhere.
    before = subprocess.run(['xcrun', 'vtool', '-show-build', str(obj)], capture_output=True, text=True, env=env)
    print('ARMCPU platform before stamp:\n' + (before.stdout or before.stderr), flush=True)
    stamped = out / 'ArmCpu.ios.o'
    if stamped.exists():
        stamped.unlink()
    subprocess.run(['xcrun', 'vtool', '-set-build-version', 'ios', '18.0', '18.0',
                    '-replace', '-output', str(stamped), str(obj)], check=True, env=env)
    shutil.move(str(stamped), str(obj))
    platform_report = subprocess.run(['xcrun', 'vtool', '-show-build', str(obj)],
                                     capture_output=True, text=True, env=env).stdout
    print(platform_report)
    archive = out / 'libArmCpu.a'
    # libtool appends to an existing archive: an earlier host build in the same
    # directory would keep its macOS object first and the kernel link would pick it.
    archive.unlink(missing_ok=True)
    subprocess.run(['xcrun', 'libtool', '-static', '-o', str(archive), str(obj)], check=True, env=env)
    report = {'host': platform.machine(), 'target': target, 'darwin_major': int(darwin),
        'build_tree': str(tree),
        'source': str(source), 'archive': str(archive),
        'image_verification': 'skipped by request',
        'command': command, 'runtime_qualified': False, 'object_platform': platform_report,
        'hardware_access': 'DT GICv3 redistributors, EL1 virtual timer, PSCI CPU_ON/CPU_OFF'}
    (out / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
    export = DEVICE / 'mac-build/armcpu'
    export.mkdir(parents=True, exist_ok=True)
    for name in ['libArmCpu.a', 'build-report.json', 'build.log']:
        shutil.copyfile(out / name, export / name)
    print('Compiled Diting PSCI/GICv3 CPU archive:', archive)


if __name__ == '__main__':
    main()
