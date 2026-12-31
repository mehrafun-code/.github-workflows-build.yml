"""Audio -> dialogue ke tukde -> text (Whisper) -> Hindi/Punjabi."""
import os
import queue
import sys
import threading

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


def transcribe(model, audio, language=None):
    segments, _ = model.transcribe(audio, language=language, vad_filter=True,
                                   beam_size=1, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).strip()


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
            from deep_translator import GoogleTranslator
            translator = GoogleTranslator(source="auto", target=self.target)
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
                text = transcribe(Session._model, audio, self.source)
                if text and not self.stop.is_set():
                    self.events.put(("subtitle", (translator.translate(text) or text, text)))
            except Exception as e:
                self.events.put(("status", f"Translate error: {e}"))
