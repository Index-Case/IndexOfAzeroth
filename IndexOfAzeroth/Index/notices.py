# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import pagesettings

SETTINGS = {"trade": "cc.noticesTrade", "lfm": "cc.noticesLfm"}


def switches(path=None):
    kept = pagesettings.load(path)
    return {kind: kept.get(key, True) is not False for kind, key in SETTINGS.items()}


def touches(changes):
    return isinstance(changes, dict) and any(key in changes for key in SETTINGS.values())


def write(hub, path=None):
    shared = getattr(hub, "shared", None)
    return bool(shared and shared.set_notices(switches(path)))
