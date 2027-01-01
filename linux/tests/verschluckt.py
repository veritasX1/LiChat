"""GTK only prints what goes wrong in a click, and Python what goes wrong in a thread: the window test went on and was green (31.12., with Mastodon
alone every lock ended in an error). Here such a test ends with 3. Loaded by nie_echt, only for window tests."""
import atexit
import os
import sys
import threading

FOUND = []
_exit, _show, _show_thread = os._exit, sys.excepthook, threading.excepthook


def place(trace):
    while trace is not None and trace.tb_next is not None:
        trace = trace.tb_next
    return f"{os.path.basename(trace.tb_frame.f_code.co_filename)}:{trace.tb_lineno}" if trace else "?"


def in_window(kind, error, trace):
    if trace is None or trace.tb_frame.f_code.co_name != "<module>":          # the test itself: that ends it anyway
        FOUND.append(f"{kind.__name__} {place(trace)}")
    _show(kind, error, trace)


def in_thread(args):
    if args.exc_type is not SystemExit:
        FOUND.append(f"{args.exc_type.__name__} {place(args.exc_traceback)}")
    _show_thread(args)


def leave(code=0):
    if FOUND and code == 0:
        print(f"VERSCHLUCKT: {len(FOUND)} Fehler, " + ", ".join(sorted(set(FOUND))), flush=True)
        code = 3
    _exit(code)


def at_the_end():
    if FOUND:
        sys.stdout.flush(), sys.stderr.flush()
        leave()


if os.path.basename(sys.argv[0]).startswith("test_gui") and os._exit is not leave:
    sys.excepthook, threading.excepthook, os._exit = in_window, in_thread, leave
    atexit.register(at_the_end)
