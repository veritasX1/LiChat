"""Draws a TGS (Lottie) sticker with the system's rlottie in a process of its own (b48db666). A tiny file can keep rlottie busy for minutes and fill
the memory, and nothing stops it from inside; a process can be ended, has little to spend, and takes nothing of LiChat with it.

    python3 -I tgs_zeichnen.py <box> <most frames>   < unpacked JSON   > „<frames> <milliseconds>\\n“ and the frames, premultiplied BGRA"""
import ctypes
import ctypes.util
import resource
import signal
import sys

NO_LIBRARY = 3
SECONDS, MEMORY = 10, 768 << 20


def telling(covered):
    """Which of these pictures stands for all, by how much each covers: many animations begin empty or with a dot. As on Android."""
    return next(n for n, much in enumerate(covered) if 2 * much >= max(covered))


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (4 * SECONDS, 4 * SECONDS))          # it draws on several cores
    resource.setrlimit(resource.RLIMIT_DATA, (MEMORY, MEMORY))
    ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0)                       # PR_SET_PDEATHSIG: LiChat ends, this ends


def library():
    for name in ("librlottie.so.0-1", ctypes.util.find_library("rlottie")):
        try:
            return ctypes.CDLL(name) if name else None
        except OSError:
            continue
    return None


def main(box, most):
    limits()
    lib = library()
    if lib is None:
        return NO_LIBRARY
    lib.lottie_animation_from_data.restype = ctypes.c_void_p
    lib.lottie_animation_from_data.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.lottie_animation_get_totalframe.restype = ctypes.c_size_t
    lib.lottie_animation_get_totalframe.argtypes = [ctypes.c_void_p]
    lib.lottie_animation_get_framerate.restype = ctypes.c_double
    lib.lottie_animation_get_framerate.argtypes = [ctypes.c_void_p]
    lib.lottie_animation_render.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t]
    animation = lib.lottie_animation_from_data(sys.stdin.buffer.read(), b"tgs", b"")
    if not animation:
        return 1
    total = max(1, lib.lottie_animation_get_totalframe(animation))
    step = max(1, total // most)
    numbers = range(0, total, step)
    buffer = (ctypes.c_uint32 * (box * box))()
    out = sys.stdout.buffer
    if most == 1:                          # one for all
        numbers, covered = sorted({total * part // 4 for part in range(4)}), []
        for number in numbers:
            lib.lottie_animation_render(animation, number, buffer, box, box, box * 4)
            covered.append(box * box - bytes(buffer)[3::4].count(0))
        numbers = [numbers[telling(covered)]]
    out.write(b"%d %d\n" % (len(numbers), max(16, int(1000 * step / (lib.lottie_animation_get_framerate(animation) or 30.0)))))
    for number in numbers:
        lib.lottie_animation_render(animation, number, buffer, box, box, box * 4)
        out.write(buffer)
    out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2])))
