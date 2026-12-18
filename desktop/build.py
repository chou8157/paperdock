"""Build a native installer, then test the installed files with public samples."""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from paperdock import __version__

WORK = ROOT / 'build' / 'desktop'
DIST = ROOT / 'dist'
FROZEN = WORK / 'frozen'
NAME = 'PaperDock-' + __version__


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def icons():
    # Same geometry as web/logo.svg, rasterized without system fonts or converters.
    im = Image.new('RGBA', (44*48, 44*48))
    draw = ImageDraw.Draw(im)
    def box(*coords):
        return tuple(v * 48 for v in coords)
    draw.rounded_rectangle(box(0, 0, 44, 44), 12*48, '#2859db')
    draw.polygon(box(10, 13, 29, 7, 35, 29, 16, 35), '#99c0ff')
    draw.polygon(box(14, 12, 27, 12, 33, 18, 33, 35, 14, 35), 'white')
    draw.polygon(box(27, 12, 27, 19, 33, 19), '#f8b540')
    for y, x in [(23, 29), (28, 25)]:
        draw.rounded_rectangle(box(16.9, y-1.1, x+1.1, y+1.1), 53, '#2859db')
    im.resize((40, 40), Image.Resampling.LANCZOS).save(WORK / 'logo.png')
    im.resize((1024, 1024), Image.Resampling.LANCZOS).save(
        WORK / ('PaperDock.icns' if sys.platform == 'darwin' else 'PaperDock.ico'))


def macos():
    app = FROZEN / 'PaperDock.app'
    dmg = DIST / (NAME + '-macOS-arm64.dmg')
    run('codesign', '--verify', '--deep', '--strict', app)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        stage = Path(tmp) / 'image'
        stage.mkdir()
        run('ditto', '--noextattr', '--norsrc', app, stage / app.name)
        (stage / 'Applications').symlink_to('/Applications')
        run('hdiutil', 'create', '-ov', '-fs', 'HFS+', '-format', 'UDZO',
            '-volname', 'PaperDock', '-srcfolder', stage, dmg)
        run('hdiutil', 'verify', '-quiet', dmg)
        mount = Path(tmp) / 'mount'
        run('hdiutil', 'attach', '-quiet', '-readonly', '-nobrowse', '-noautoopen', '-mountpoint', mount, dmg)
        try:
            assert os.readlink(mount / 'Applications') == '/Applications'
            copy = Path(tmp) / '安装 检查' / app.name
            run('ditto', mount / app.name, copy)
        finally:
            run('hdiutil', 'detach', '-quiet', mount)
        run('codesign', '--verify', '--deep', '--strict', copy)
        run(sys.executable, 'tests/verify_installer.py', copy / 'Contents' / 'MacOS' / 'PaperDock')
    return dmg


def windows():
    iscc = shutil.which('ISCC.exe') or Path(os.environ['ProgramFiles(x86)']) / 'Inno Setup 6' / 'ISCC.exe'
    run(iscc, '/Qp', '/DAppVersion=' + __version__, 'desktop/PaperDock.iss')
    setup = DIST / (NAME + '-Windows-x64-Setup.exe')
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / '安装 检查' / 'PaperDock'
        opts = ['/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART']
        run(setup, *opts, '/DIR=' + str(target), '/NOICONS')
        try:
            run(sys.executable, 'tests/verify_installer.py', target / 'PaperDock.exe')
        finally:
            run(target / 'unins000.exe', *opts)
        if (target / 'PaperDock.exe').exists():
            raise RuntimeError('Uninstall failed')
    return setup


def main():
    if (sys.platform, platform.machine().lower()) not in {('darwin', 'arm64'), ('win32', 'amd64')}:
        raise SystemExit('Requires Apple Silicon or Windows x64')
    if sys.prefix == sys.base_prefix:
        raise SystemExit('Create a dedicated project virtualenv first')
    WORK.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(exist_ok=True)
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(WORK / 'cache')
    icons()
    run(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', FROZEN,
        '--workpath', WORK / 'build', 'desktop/PaperDock.spec')
    installer = macos() if sys.platform == 'darwin' else windows()
    print('Verified:', installer.name, installer.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
