# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os

try:
    import wayloop
except ImportError:
    wayloop = None

MODE = os.environ.get("WCC_WAYLOOP", "rust").strip().lower()


def available(name):
    return MODE in ("rust", "check") and hasattr(wayloop, name)


def call(name, *args):
    global MODE
    if not available(name):
        return None
    try:
        return getattr(wayloop, name)(*args)
    except (TypeError, OverflowError):
        return None
    except BaseException as exc:
        if type(exc).__name__ != "PanicException":
            raise
        MODE = ""
        import serverlog
        serverlog.log_note(f"Using Python after wayloop.{name} failed ({exc})")
        return None
