"""Windows process loopback capture: sirf chune hue app (aur uske child process) ki audio."""
import ctypes as C
import threading
import uuid

import numpy as np

RATE, CHANNELS = 48000, 2


class GUID(C.Structure):
    _fields_ = [("b", C.c_ubyte * 16)]

    def __init__(self, s):
        super().__init__()
        self.b[:] = uuid.UUID(s).bytes_le


class WAVEFORMATEX(C.Structure):
    _pack_ = 1
    _fields_ = [("wFormatTag", C.c_uint16), ("nChannels", C.c_uint16),
                ("nSamplesPerSec", C.c_uint32), ("nAvgBytesPerSec", C.c_uint32),
                ("nBlockAlign", C.c_uint16), ("wBitsPerSample", C.c_uint16),
                ("cbSize", C.c_uint16)]


class ActivationParams(C.Structure):
    _fields_ = [("type", C.c_uint32), ("pid", C.c_uint32), ("mode", C.c_uint32)]


class PROPVARIANT(C.Structure):
    _fields_ = [("vt", C.c_uint16), ("r1", C.c_uint16), ("r2", C.c_uint16),
                ("r3", C.c_uint16), ("cbSize", C.c_uint32), ("pData", C.c_void_p)]


IID_AUDIO_CLIENT = "1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"
IID_CAPTURE_CLIENT = "C8ADBD64-E71E-48a0-A4DE-185C395CD317"
HANDLER_IIDS = [bytes(GUID(s).b) for s in (
    "00000000-0000-0000-C000-000000000046",   # IUnknown
    "41D949AB-9862-444A-80F6-C261334DA5EB",   # completion handler
    "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")]  # IAgileObject


def check(hr, what):
    if hr < 0:
        raise OSError(f"{what} fail hua (0x{hr & 0xFFFFFFFF:08X})")


def call(obj, index, argtypes, *args):
    """COM object ka vtable method number `index` chalata hai."""
    vtbl = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p)))[0]
    fn = C.WINFUNCTYPE(C.c_long, C.c_void_p, *argtypes)(vtbl[index])
    return fn(obj, *args)


def release(obj):
    if obj:
        call(obj, 2, [])


class CompletionHandler:
    """IActivateAudioInterfaceCompletionHandler ka chhota implementation."""

    def __init__(self):
        self.done = threading.Event()
        F = C.WINFUNCTYPE
        QI = F(C.c_long, C.c_void_p, C.POINTER(GUID), C.POINTER(C.c_void_p))
        REF = F(C.c_ulong, C.c_void_p)
        DONE = F(C.c_long, C.c_void_p, C.c_void_p)

        def query(this, riid, out):
            if bytes(riid.contents.b) in HANDLER_IIDS:
                out[0] = this
                return 0
            out[0] = None
            return -2147467262  # E_NOINTERFACE

        def completed(this, op):
            self.done.set()
            return 0

        self.funcs = (QI(query), REF(lambda this: 1), REF(lambda this: 1), DONE(completed))
        self.vtbl = (C.c_void_p * 4)(*[C.cast(f, C.c_void_p) for f in self.funcs])
        self.obj = C.pointer(C.cast(self.vtbl, C.c_void_p))
        self.ptr = C.cast(self.obj, C.c_void_p)


# Windows baad mein bhi handler ko chhoo sakta hai, isliye inhe zinda rakhte hain.
_keep_alive = []


def activate(pid):
    params = ActivationParams(1, pid, 0)  # process loopback, include process tree
    prop = PROPVARIANT(65, 0, 0, 0, C.sizeof(params), C.addressof(params))  # VT_BLOB
    handler = CompletionHandler()
    _keep_alive.append((handler, params, prop))
    op = C.c_void_p()
    fn = C.WinDLL("Mmdevapi.dll").ActivateAudioInterfaceAsync
    fn.restype = C.c_long
    fn.argtypes = [C.c_wchar_p, C.POINTER(GUID), C.POINTER(PROPVARIANT),
                   C.c_void_p, C.POINTER(C.c_void_p)]
    check(fn("VAD\\Process_Loopback", C.byref(GUID(IID_AUDIO_CLIENT)), C.byref(prop),
             handler.ptr, C.byref(op)), "Audio activate")
    if not handler.done.wait(5):
        raise OSError("Windows ne audio capture ka jawab nahi diya")
    result, client = C.c_long(), C.c_void_p()
    check(call(op, 3, [C.POINTER(C.c_long), C.POINTER(C.c_void_p)],
               C.byref(result), C.byref(client)), "GetActivateResult")
    release(op)
    check(result.value, "Is app ki audio pakadna")
    return client


def to_16k_mono(raw):
    """48 kHz stereo int16 bytes -> 16 kHz mono float32."""
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    mono = x.reshape(-1, CHANNELS).mean(axis=1)
    n = len(mono) // 3 * 3
    return mono[:n].reshape(-1, 3).mean(axis=1)


def capture(pid, stop, on_audio):
    """stop set hone tak on_audio(samples) bulata hai. Chup ho to khali array."""
    ole32, k32 = C.WinDLL("ole32"), C.WinDLL("kernel32")
    k32.CreateEventW.restype = C.c_void_p
    k32.CreateEventW.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_wchar_p]
    k32.WaitForSingleObject.argtypes = [C.c_void_p, C.c_uint32]
    k32.CloseHandle.argtypes = [C.c_void_p]
    ole32.CoInitializeEx(None, 0)
    client, cap, event = None, C.c_void_p(), None
    try:
        client = activate(pid)
        block = CHANNELS * 2
        fmt = WAVEFORMATEX(1, CHANNELS, RATE, RATE * block, block, 16, 0)
        # LOOPBACK | EVENTCALLBACK | AUTOCONVERTPCM
        flags = 0x00020000 | 0x00040000 | 0x80000000
        check(call(client, 3, [C.c_int, C.c_uint32, C.c_int64, C.c_int64,
                               C.POINTER(WAVEFORMATEX), C.c_void_p],
                   0, flags, 2_000_000, 0, C.byref(fmt), None), "Audio initialize")
        event = k32.CreateEventW(None, 0, 0, None)
        check(call(client, 13, [C.c_void_p], event), "SetEventHandle")
        check(call(client, 14, [C.POINTER(GUID), C.POINTER(C.c_void_p)],
                   C.byref(GUID(IID_CAPTURE_CLIENT)), C.byref(cap)), "GetService")
        check(call(client, 10, []), "Audio start")
        empty = np.zeros(0, dtype=np.float32)
        while not stop.is_set():
            k32.WaitForSingleObject(event, 100)
            chunks = []
            while True:
                size = C.c_uint32()
                check(call(cap, 5, [C.POINTER(C.c_uint32)], C.byref(size)), "PacketSize")
                if not size.value:
                    break
                data, frames, fl = C.c_void_p(), C.c_uint32(), C.c_uint32()
                check(call(cap, 3, [C.POINTER(C.c_void_p), C.POINTER(C.c_uint32),
                                    C.POINTER(C.c_uint32), C.c_void_p, C.c_void_p],
                           C.byref(data), C.byref(frames), C.byref(fl), None, None),
                      "GetBuffer")
                n = frames.value * block
                chunks.append(bytes(n) if fl.value & 2 else C.string_at(data, n))
                check(call(cap, 4, [C.c_uint32], frames.value), "ReleaseBuffer")
            on_audio(to_16k_mono(b"".join(chunks)) if chunks else empty)
        call(client, 11, [])
    finally:
        release(cap)
        release(client)
        if event:
            k32.CloseHandle(event)
        ole32.CoUninitialize()
