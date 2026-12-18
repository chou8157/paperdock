"""Build with desktop/build.py on the target platform."""
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

if sys.version_info < (3, 11):
    import tomli as tomllib
else:
    import tomllib

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from paperdock import __version__

mac = sys.platform == 'darwin'
work = root / 'build' / 'desktop'
icon = str(work / ('PaperDock.icns' if mac else 'PaperDock.ico'))
config = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))
data = [(str(work / 'logo.png'), '.'), (str(root / 'THIRD_PARTY.md'), '.'),
        (str(root / 'docs' / 'manual.html'), 'docs'), (str(root / 'docs' / 'workbench.png'), 'docs')]
# Use exactly the same public runtime data as the wheel. No recursive project copy.
for package, files in config['tool']['setuptools']['package-data'].items():
    for name in files:
        path = Path(*package.split('.')) / name
        if not (root / path).is_file() or (root / path).is_symlink():
            raise ValueError(path)
        data.append((str(root / path), str(path.parent)))

python_license = next(p / 'LICENSE.txt' for p in [Path(sys.base_prefix), Path(sysconfig.get_path('stdlib'))]
                      if (p / 'LICENSE.txt').is_file())
data.append((str(python_license), 'licenses/python'))
for lib in ['tcl', 'tk']:
    data.append((str(root / 'desktop' / (lib + '-license.txt')), 'licenses'))
for package in ['numpy', 'opencv-python-headless', 'Pillow', 'pypdf', 'typing_extensions', 'pyinstaller']:
    dist = distribution(package)
    notices = [f for f in dist.files if '.dist-info/' in str(f) and f.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE'))]
    if not notices:
        raise ValueError(f'Missing license for {package}')
    for notice in notices:
        data.append((str(dist.locate_file(notice)), f'licenses/{package}'))

a = Analysis([str(root / 'desktop' / 'launcher.py')], pathex=[str(root)], datas=data)
# The optional Windows video plugin is not used by the photo tools.
a.binaries = [b for b in a.binaries if not Path(b[0]).name.lower().startswith('opencv_videoio_ffmpeg')]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='PaperDock', console=False,
          icon=icon, upx=False, target_arch='arm64' if mac else None)
appdir = COLLECT(exe, a.binaries, a.datas, name='PaperDock', upx=False)
if mac:
    app = BUNDLE(appdir, name='PaperDock.app', icon=icon, bundle_identifier='com.github.chou8157.paperdock',
                 version=__version__, info_plist={'CFBundleShortVersionString': __version__,
                 'CFBundleVersion': __version__, 'LSMinimumSystemVersion': '15.0',
                 'NSHighResolutionCapable': True, 'CFBundleDisplayName': 'PaperDock'})
