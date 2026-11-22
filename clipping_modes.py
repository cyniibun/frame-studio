"""Shared clipping policies. Existing sports/narrative profiles remain readable."""
from pathlib import Path

VERSION = 1
POLICY_VERSIONS = {'performance': 3, 'dj_angles': 2}
MODES = {
    'dj_angles': ('DJ Sets / Camera Cuts', False, 'Fast local camera cuts for fixed-angle DJ sets. Keep continuous angles together, ignore matching-view flashes, and preserve original audio. No speech or AI grouping.'),
    'scenepack': ('Scenepack / Girlipop', False, 'Keep complete expressions, poses, entrances and gestures. Aim for useful 2–8 second moments when supported; never split a gesture to meet a duration. Close/wide views, camera angles or lighting changes within the same ongoing performance or gesture stay together.'),
    'movie_edit': ('Movie Edit Moments', True, 'Create short coherent actions, reactions or lines for edits, roughly 3–15 seconds when supported. Split at a completed moment, not every camera angle.'),
    'movie_scene': ('Movie / TV Full Scenes', True, 'Preserve full conversations across angles and speakers. Split only at real changes of location, time or event.'),
    'sports_play': ('Sports Plays', False, 'Keep setup, play, payoff and immediate reaction together. Replays and alternate angles of the same incident stay together. Split unrelated plays.'),
    'reaction': ('Reactions', True, 'Keep each complete gesture, handshake, interaction or spoken reaction together. Already-short coherent sources should remain intact. Different camera angles alone are not new reactions.'),
    'action_sport': ('Action Sports', False, 'Keep approach, trick and landing together. Split unrelated attempts or runs, never split the landing.'),
    'performance': ('DJ / Performance', False, 'Keep coherent performance and crowd moments. Do not treat song lyrics as dialogue scenes. No beat or drop detection is implied. For fixed-angle DJ camera cuts, use DJ Sets / Camera Cuts.'),
    'vlog': ('Vlog / Lifestyle', True, 'Separate activities and locations, preserving complete spoken thoughts and conversations across camera angles.'),
    'scenic': ('Scenic / Drone', False, 'Keep useful visual shots and smooth camera movements intact. Ignore minor changes of lighting or movement.'),
}
LEGACY = {'sports', 'narrative'}


def validate(mode):
    if mode not in MODES and mode not in LEGACY:
        raise ValueError('Choose a supported clipping mode.')
    return mode


def identity(mode):
    validate(mode)
    return mode if mode in LEGACY else f'{mode}_v{POLICY_VERSIONS.get(mode, VERSION)}'


def speech(mode):
    validate(mode)
    return mode in LEGACY or MODES[mode][1]


def options():
    return [{'id': key, 'label': value[0], 'speech': value[1], 'description': value[2]} for key, value in MODES.items()]


def suggest(path):
    path = Path(path)
    name = path.stem.lower()
    context = str(path).lower()
    if any(s in name for s in ('scenepack', 'scene pack', 'scene_pack')):
        return 'scenepack'
    if any(s in name for s in ('vlog', 'tour', '24h', 'fashion_week', 'fashion week')):
        return 'vlog'
    if any(word in name for word in ('dj set', 'dj_set', 'b2b', 'boiler room', 'boiler_room', 'full set', 'full_set', 'kindred', 'syber')):
        return 'dj_angles'
    for words, mode in [ (('reaction', 'sideline', 'handshake', 'manager'), 'reaction'),
                        (('snowboard', 'skateboard', 'skiing', 'surfing'), 'action_sport'),
                        (('!movies', '!shows'), 'movie_edit'),
                        (('!girliepop',), 'scenepack'),
                        (('!sports', 'football', 'basketball'), 'sports_play'),
                        (('drone', 'scenic'), 'scenic'),
                        (('!vlogs', '!money', 'lifestyle'), 'vlog'),
                        (('festival', 'boiler', 'dj', 'car sets', 'car_sets', 'b2b', 'full set', 'full_set', 'live @', 'live_@', 'kindred', 'rave', 'teletech', 'intercell', 'syber'), 'performance')]:
        if any(word in context for word in words):
            return mode
    return 'scenic'


def resolve(selected, profile, overrides=None):
    if profile != 'auto':
        validate(profile)
    overrides = overrides or {}
    if not isinstance(overrides, dict) or set(overrides) - set(selected):
        raise ValueError('Mode overrides must refer to selected videos.')
    return {p: validate(overrides.get(p) or (suggest(p) if profile == 'auto' else profile)) for p in selected}
