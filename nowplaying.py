"""What is playing, read from Windows' media controls with ctypes, so nothing extra is installed."""
import ctypes
import io
import time
from ctypes import wintypes as w

combase = ctypes.WinDLL("combase")
shcore = ctypes.WinDLL("shcore")


class GUID(ctypes.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        super().__init__()
        ctypes.oledll.ole32.CLSIDFromString("{%s}" % text, ctypes.byref(self))


MANAGER_STATICS = GUID("2050c4ee-11a0-57de-aed7-c97c70338245")
ASYNC_INFO = GUID("00000036-0000-0000-C000-000000000046")
STREAM = GUID("0000000c-0000-0000-C000-000000000046")


def call(pointer, index, *args, types=(), result=ctypes.c_long):
    """Call method number `index` of a COM object."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *types)(table[index])(pointer, *args)


def release(*pointers):
    for pointer in pointers:
        if pointer:
            call(pointer, 2, result=w.ULONG)


def get(pointer, index, kind=ctypes.c_void_p):
    value = kind()
    if call(pointer, index, ctypes.byref(value), types=(ctypes.POINTER(kind),)):
        raise OSError("media call failed")
    return value


def text(pointer, index):
    string = get(pointer, index)
    length = w.UINT()
    combase.WindowsGetStringRawBuffer.restype = ctypes.c_void_p
    buffer = combase.WindowsGetStringRawBuffer(string, ctypes.byref(length))
    value = ctypes.wstring_at(buffer, length.value) if length.value else ""
    combase.WindowsDeleteString(string)
    return value


def wait(operation, wanted=True):
    """Wait for a Windows Runtime async operation and give back its result."""
    info = ctypes.c_void_p()
    call(operation, 0, ctypes.byref(ASYNC_INFO), ctypes.byref(info),
         types=(ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)))
    status = ctypes.c_int()
    for _ in range(200):
        call(info, 7, ctypes.byref(status), types=(ctypes.POINTER(ctypes.c_int),))
        if status.value:
            break
        time.sleep(0.005)
    try:
        if status.value != 1:
            raise OSError("media call did not finish")
        return get(operation, 8) if wanted else None
    finally:
        release(info, operation)


class Media:
    def __init__(self):
        combase.RoInitialize(1)
        name, string = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager", ctypes.c_void_p()
        combase.WindowsCreateString(name, len(name), ctypes.byref(string))
        factory = ctypes.c_void_p()
        combase.RoGetActivationFactory(string, ctypes.byref(MANAGER_STATICS), ctypes.byref(factory))
        combase.WindowsDeleteString(string)
        self.manager = wait(get(factory, 6))
        release(factory)
        self.session = None

    def status(self):
        """None, or {app, playing, paused, position, length} in seconds."""
        release(self.session)
        self.session = None
        try:
            self.session = get(self.manager, 6)
            if not self.session:
                return None
            playback, timeline = get(self.session, 9), get(self.session, 8)
            state = get(playback, 7, ctypes.c_int).value
            start, end, position, updated = (get(timeline, i, ctypes.c_longlong).value for i in (6, 7, 10, 11))
            controls = get(playback, 6)  # a single video usually offers no next or previous
            skips = {name: bool(get(controls, i, ctypes.c_ubyte).value) for name, i in (("next", 12), ("previous", 13))}
            release(controls, playback, timeline)
            if state == 4 and updated > 0:  # the position is only refreshed now and then
                now = w.FILETIME()
                ctypes.windll.kernel32.GetSystemTimeAsFileTime(ctypes.byref(now))
                position += max(0, (now.dwHighDateTime << 32 | now.dwLowDateTime) - updated)
            length = max(0, end - start) / 1e7
            return {"app": text(self.session, 6), "playing": state == 4, "paused": state == 5, "length": length,
                    "position": min(length, max(0, position - start) / 1e7), **skips}
        except OSError:
            return None

    def track(self):
        """(title, artist) of the current session."""
        properties = wait(get(self.session, 7))
        try:
            return text(properties, 6), text(properties, 9)
        finally:
            release(properties)

    def picture(self):
        """The thumbnail's file bytes, or None."""
        properties = reference = content = stream = None
        try:
            properties = wait(get(self.session, 7))
            reference = get(properties, 15)
            if not reference:
                return None
            content = wait(get(reference, 6))
            stream = ctypes.c_void_p()
            if shcore.CreateStreamOverRandomAccessStream(content, ctypes.byref(STREAM), ctypes.byref(stream)):
                return None
            data, block, read = io.BytesIO(), ctypes.create_string_buffer(65536), w.ULONG()
            while data.tell() < 8_000_000:
                call(stream, 3, block, len(block), ctypes.byref(read),
                     types=(ctypes.c_void_p, w.ULONG, ctypes.POINTER(w.ULONG)))
                if not read.value:
                    break
                data.write(block.raw[:read.value])
            return data.getvalue() or None
        except OSError:
            return None
        finally:
            release(stream, content, reference, properties)

    def command(self, name, seconds=0):
        if not self.session:
            return
        try:
            if name == "seek":
                operation = ctypes.c_void_p()
                call(self.session, 24, int(seconds * 1e7), ctypes.byref(operation),
                     types=(ctypes.c_longlong, ctypes.POINTER(ctypes.c_void_p)))
            else:
                operation = get(self.session, {"next": 16, "previous": 17, "toggle": 20}[name])
            wait(operation, wanted=False)
        except OSError:
            pass
