"""Audio -> dialogue ke tukde -> text (Whisper) -> Hindi/Punjabi."""
import json
import os
import queue
import sys
import threading
import time
import urllib.parse
import urllib.request

import numpy as np

SR = 16000


class Segmenter:
    """Chuppi aane par (ya 8 second par) ek dialogue poora maanta hai."""

    def __init__(self, emit, threshold=0.006, silence=0.6, max_len=8.0):
        self.emit, self.threshold = emit, threshold
        self.silence, self.max_len = silence, max_len
        self.parts, self.length, self.quiet = [], 0.0, 0.0

    def feed(self, x):
        secs = len(x) / SR
        loud = len(x) > 0 and float(np.sqrt(np.mean(x * x))) > self.threshold
        if not loud and not self.parts:
            return
        if len(x):
            self.parts.append(x)
            self.length += secs
        # khali array = lagbhag 0.1s se koi audio nahi aaya
        self.quiet = 0.0 if loud else self.quiet + (secs or 0.1)
        if self.quiet >= self.silence or self.length >= self.max_len:
            audio = np.concatenate(self.parts)
            if self.length - self.quiet > 0.3:
                self.emit(audio)
            self.parts, self.length, self.quiet = [], 0.0, 0.0


def model_path(name="base"):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    local = os.path.join(base, "model")
    return local if os.path.isdir(local) else name  # naam ho to download hoga


def load_model():
    from faster_whisper import WhisperModel
    threads = max(2, (os.cpu_count() or 4) // 2)  # game ke liye CPU bachao
    return WhisperModel(model_path(), device="cpu", compute_type="int8", cpu_threads=threads)


def _get_json(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.load(r)


def google_direct(text, source, target):
    data = _get_json("https://translate.googleapis.com/translate_a/single",
                     {"client": "gtx", "sl": "auto", "tl": target, "dt": "t", "q": text})
    return "".join(part[0] for part in data[0] if part[0])


def google_web(text, source, target):
    from deep_translator import GoogleTranslator
    return GoogleTranslator(source="auto", target=target).translate(text)


def mymemory(text, source, target):
    data = _get_json("https://api.mymemory.translated.net/get",
                     {"q": text[:500], "langpair": f"{source or 'en'}|{target}"})
    if str(data.get("responseStatus")) != "200":
        raise OSError(data.get("responseDetails") or "MyMemory fail")
    return data["responseData"]["translatedText"]


class Translator:
    """Ek service roke to agli try karta hai; roki hui ko 60s aaraam deta hai."""

    def __init__(self, target, providers=None):
        self.target = target
        self.providers = providers or [google_direct, google_web, mymemory]
        self.blocked, self.cache = {}, {}

    def translate(self, text, source=None):
        if source == self.target:  # pehle se usi bhasha mein hai
            return text
        if text in self.cache:
            return self.cache[text]
        error = "sab translation services abhi band hain, 1 minute rukein"
        for provider in self.providers:
            if self.blocked.get(provider, 0) > time.monotonic():
                continue
            try:
                result = provider(text, source, self.target)
                if result:
                    if len(self.cache) > 500:
                        self.cache.clear()
                    self.cache[text] = result
                    return result
            except Exception as e:
                error = str(e)[:120]
                self.blocked[provider] = time.monotonic() + 60
        raise OSError(error)


def transcribe(model, audio, language=None):
    segments, info = model.transcribe(audio, language=language, vad_filter=True,
                                   beam_size=1, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).strip(), info.language


class Session:
    """Ek Start se Stop tak. UI `events` queue se (type, text) padhta hai."""
    _model = None

    def __init__(self, pid, target, source):
        self.pid, self.target, self.source = pid, target, source
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.audio = queue.Queue(maxsize=3)
        threading.Thread(target=self._work, daemon=True).start()

    def _push(self, audio):
        if self.audio.full():  # peeche reh gaye to purana dialogue chhodo
            try:
                self.audio.get_nowait()
            except queue.Empty:
                pass
        self.audio.put(audio)

    def _listen(self):
        try:
            import winaudio
            winaudio.capture(self.pid, self.stop, Segmenter(self._push).feed)
        except Exception as e:
            self.events.put(("error", f"Audio error: {e}"))
            self.stop.set()

    def _work(self):
        try:
            self.events.put(("status", "Model load ho raha hai..."))
            if Session._model is None:
                Session._model = load_model()
            translator = Translator(self.target)
        except Exception as e:
            self.events.put(("error", f"Start nahi hua: {e}"))
            return
        if self.stop.is_set():
            return
        threading.Thread(target=self._listen, daemon=True).start()
        self.events.put(("status", "Sun raha hoon..."))
        while not self.stop.is_set():
            try:
                audio = self.audio.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                text, language = transcribe(Session._model, audio, self.source)
            except Exception as ex:
                self.events.put(("status", f"Sunne mein error: {ex}"))
                continue
            if not text or self.stop.is_set():
                continue
            try:
                result = translator.translate(text, language)
                self.events.put(("status", "Sun raha hoon..."))
            except OSError as ex:
                result = text  # translation na ho to original dialogue dikhao
                self.events.put(("status", f"Translation abhi nahi hua: {ex}"))
            self.events.put(("subtitle", (result, text)))
