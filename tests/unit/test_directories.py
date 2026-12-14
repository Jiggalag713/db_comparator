"""Module contains tests for configuration.directories"""
import os
import re
from pathlib import Path

import pytest

from configuration.directories import Directories


def test_set_result_dir_env_override(tmp_path, monkeypatch):
    """COMPARATOR_RESULTS_DIR overrides result dir; timestamp has no colons"""
    monkeypatch.setenv('COMPARATOR_RESULTS_DIR', str(tmp_path))
    directories = Directories('Windows')
    result_dir = directories.result_dir
    assert result_dir.startswith(str(tmp_path))
    assert result_dir.endswith(os.sep)
    timestamp = os.path.basename(os.path.normpath(result_dir))
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}', timestamp)
    assert os.path.isdir(result_dir)


def test_mkdir_failure_raises(tmp_path, monkeypatch):
    """Directory creation failure is reported as RuntimeError"""
    def boom(self, *args, **kwargs):
        raise OSError('permission denied')

    monkeypatch.setattr(Path, 'mkdir', boom)
    with pytest.raises(RuntimeError, match='Cannot create directory'):
        Directories._mkdir(  # pylint: disable=protected-access
            str(tmp_path / 'unreachable'))
