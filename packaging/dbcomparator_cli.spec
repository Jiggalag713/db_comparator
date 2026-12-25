# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the CLI application (headless mode)"""

import os

ROOT = os.path.dirname(SPECPATH)

a = Analysis(
    [os.path.join(ROOT, "headless.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[],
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
    name="dbcomparator-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=os.path.join(ROOT, "packaging", "icons", "dbcomparator.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="dbcomparator-cli",
)
