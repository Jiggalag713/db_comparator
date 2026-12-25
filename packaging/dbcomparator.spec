# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the GUI application (main window)"""

import os

ROOT = os.path.dirname(SPECPATH)

a = Analysis(
    [os.path.join(ROOT, "main_file.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(os.path.join(ROOT, "resources"), "resources")],
    hiddenimports=[
        "sqlalchemy.dialects.mysql",
        "sqlalchemy.dialects.postgresql",
        "pymysql",
        "psycopg",
        "duckdb",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="dbcomparator",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(ROOT, "packaging", "icons", "dbcomparator.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="dbcomparator",
)
