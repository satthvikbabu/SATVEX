"""Voice input (microphone -> text) and voice output (text -> speech) for SATVEX.

Speech input engines:
  * "whisper" - offline, via faster-whisper (optional install, private, no internet after first model download)
  * "google"  - online Google Web Speech (audio is sent to Google)
  * "auto"    - whisper when installed, otherwise google
"""
import importlib.util
import logging
import queue
import re
import threading

log = logging.getLogger("satvex.voice")


class VoiceError(Exception):
    """A user-facing voice problem (message is safe to show in the UI)."""


# --------------------------------------------------------------------------- text helpers
def strip_markdown(text):
    text = re.sub(r"```.*?```", " (code omitted) ", text or "", flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__|\*|_)(\S.*?\S|\S)\1", r"\2", text)
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", "", text, flags=re.M)
    return re.sub(r"[ \t]+", " ", text).strip()


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


# --------------------------------------------------------------------------- speech output
class Speaker:
    """One background thread owns the pyttsx3 engine; replies are queued and can be stopped.

    (Creating a new engine per reply in separate threads caused overlapping speech and
    'run loop already started' errors.)
    """

    def __init__(self, on_error=None, rate_getter=None):
        self._queue = queue.Queue()
        self._stop = threading.Event()
        self._thread = None
        self._engine = None
        self._lock = threading.Lock()
        self.on_error = on_error
        self.rate_getter = rate_getter
        self.speaking = False

    def say(self, text):
        text = strip_markdown(text)[:5000]
        if not text:
            return
        self._stop.clear()
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="satvex-tts", daemon=True)
                self._thread.start()
        self._queue.put(text)

    def stop(self):
        self._stop.set()
        try:
            while True:
                self._queue.get_nowait()
        except queue.Empty:
            pass
        engine = self._engine
        if engine is not None and self.speaking:
            try:
                engine.stop()
            except Exception:
                pass

    def _report(self, message):
        log.warning(message)
        if self.on_error:
            try:
                self.on_error(message)
            except Exception:
                pass

    def _init_engine(self):
        import pyttsx3
        self._engine = pyttsx3.init()

    def _run(self):
        try:
            import pythoncom  # pyttsx3's SAPI5 driver needs COM initialised in this thread
            pythoncom.CoInitialize()
        except Exception:
            pass
        try:
            self._init_engine()
        except Exception as exc:
            self._report(f"Voice output unavailable: {exc}")
            return
        while True:
            text = self._queue.get()
            if self._stop.is_set():
                continue
            try:
                if self.rate_getter:
                    self._engine.setProperty("rate", int(self.rate_getter()))
                self.speaking = True
                for sentence in split_sentences(text):
                    if self._stop.is_set():
                        break
                    self._engine.say(sentence)
                    self._engine.runAndWait()
            except Exception as exc:
                self._report(f"Voice output problem: {exc}")
                try:
                    self._init_engine()
                except Exception:
                    return
            finally:
                self.speaking = False


# --------------------------------------------------------------------------- speech input
def whisper_available():
    return importlib.util.find_spec("faster_whisper") is not None


def microphone_status():
    """Return (ok, message). Explains exactly what to install if voice input can't work."""
    try:
        import speech_recognition as sr
    except ImportError:
        return False, "The SpeechRecognition package is missing.\n\nRun SATVEX_Setup.bat again, then restart SATVEX."
    try:
        sr.Microphone.get_pyaudio()
    except Exception as exc:
        return False, ("Microphone support (PyAudio) is not installed.\n\n"
                       "Double-click Install_Voice_Input.bat, then restart SATVEX.\n\n"
                       f"Details: {exc}")
    if not list_input_devices():
        return False, "No microphone was found. Plug in or enable a microphone in Windows Sound settings."
    return True, ""


def list_input_devices():
    """[(index, name)] for input devices on the default host API (avoids MME/WASAPI duplicates)."""
    try:
        import pyaudio
    except ImportError:
        return []
    pa = pyaudio.PyAudio()
    try:
        try:
            default_api = pa.get_default_host_api_info().get("index")
        except Exception:
            default_api = None
        devices = []
        for i in range(pa.get_device_count()):
            try:
                info = pa.get_device_info_by_index(i)
            except Exception:
                continue
            if info.get("maxInputChannels", 0) > 0 and (default_api is None or info.get("hostApi") == default_api):
                devices.append((i, str(info.get("name", f"Device {i}"))))
        return devices
    finally:
        pa.terminate()


_whisper_models = {}
_whisper_lock = threading.Lock()


def _get_whisper(name, on_status=None):
    with _whisper_lock:
        if name not in _whisper_models:
            if on_status:
                on_status(f"Loading offline speech model '{name}' (the first time it downloads ~75-250 MB)...")
            from faster_whisper import WhisperModel
            _whisper_models[name] = WhisperModel(name, device="cpu", compute_type="int8")
        return _whisper_models[name]


def resolve_engine(engine):
    engine = (engine or "auto").lower()
    if engine == "auto":
        return "whisper" if whisper_available() else "google"
    if engine == "whisper" and not whisper_available():
        raise VoiceError("Offline speech recognition (faster-whisper) is not installed.\n"
                         "Run Install_Voice_Input.bat and choose Y for offline recognition, "
                         "or switch the speech engine to Google in Settings.")
    return engine


def transcribe_once(device_index=None, engine="auto", whisper_model="base", on_status=None, language="en"):
    """Record one phrase from the microphone and return the recognised text."""
    import speech_recognition as sr

    status = on_status or (lambda _msg: None)
    engine = resolve_engine(engine)
    valid = {i for i, _ in list_input_devices()}
    if device_index is not None and device_index not in valid:
        log.info("Saved microphone %s not available; using system default", device_index)
        device_index = None

    if engine == "whisper":
        _get_whisper(whisper_model, status)  # load before recording so the user isn't cut off

    recognizer = sr.Recognizer()
    recognizer.dynamic_energy_threshold = True
    recognizer.pause_threshold = 0.9
    try:
        with sr.Microphone(device_index=device_index) as source:
            status("Calibrating microphone - stay quiet for a moment...")
            recognizer.adjust_for_ambient_noise(source, duration=1.0)
            status("Listening... speak now.")
            audio = recognizer.listen(source, timeout=8, phrase_time_limit=20)
    except sr.WaitTimeoutError:
        raise VoiceError("No speech detected. Click Mic, wait for 'Listening...', then speak.") from None
    except OSError as exc:
        raise VoiceError(f"The microphone could not be opened ({exc}). Pick another microphone in Settings.") from None

    status("Transcribing...")
    if engine == "whisper":
        import numpy as np
        raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        model = _get_whisper(whisper_model, status)
        segments, _info = model.transcribe(samples, language=language, beam_size=1, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        if not text:
            raise VoiceError("I couldn't make out any words. Try again a little closer to the microphone.")
        return text

    try:
        return recognizer.recognize_google(audio, language="en-US" if language == "en" else language)
    except sr.UnknownValueError:
        raise VoiceError("Google couldn't understand the recording. Try a short, clear sentence.") from None
    except sr.RequestError as exc:
        raise VoiceError(f"Google speech service unavailable ({exc}). Check your internet connection, "
                         "or install offline recognition with Install_Voice_Input.bat.") from None
