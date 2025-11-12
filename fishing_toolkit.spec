# -*- mode: python ; coding: utf-8 -*-
import pkgutil

import rasterio

# list all rasterio and fiona submodules, to include them in the package
additional_packages = list()
for package in pkgutil.iter_modules(rasterio.__path__, prefix="rasterio."):
    additional_packages.append(package.name)

# Include gdal_data and proj_data
gdal_data_path = os.path.join(os.path.dirname(rasterio.__file__), 'gdal_data')
proj_data_path = os.path.join(os.path.dirname(rasterio.__file__), 'proj_data')

data = [
    ('R_model.R', '.'),  # Include R_model.R in the root of the bundle
    ('C:\\Program Files\\R\\R-4.4.1', 'R-4.4.1'),  # Include the entire R installation directory
    ('gis', 'gis'),  # Include the gis directory
    ('logo.jpg', '.'),
    ('app.ico', '.'),
    ('.app_config', '.')
]

if os.path.exists(gdal_data_path):
    data.append((gdal_data_path, 'rasterio/gdal_data'))
if os.path.exists(proj_data_path):
    data.append((proj_data_path, 'rasterio/proj_data'))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=data,
    hiddenimports=additional_packages,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='fishing_toolkit',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='app.ico'
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='fishing_toolkit',
)
