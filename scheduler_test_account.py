"""Tests use a stand-in TikTok handle so they pass on any machine, whatever frame.json says."""
from unittest.mock import patch

ACCOUNT = 'frame_test'
_patches = []


def use_test_account():
    import frame_config, schedule, schedule_studio, schedule_worker
    _patches[:] = [patch.object(frame_config, 'TIKTOK_ACCOUNT', ACCOUNT), patch.object(schedule, 'ACCOUNT', ACCOUNT),
                   patch.object(schedule_studio, 'ACCOUNT', ACCOUNT),
                   patch.object(schedule_worker, 'TARGET', f'https://www.tiktok.com/@{ACCOUNT}/video/')]
    for item in _patches:
        item.start()


def restore_account():
    for item in reversed(_patches):
        item.stop()
    _patches.clear()
