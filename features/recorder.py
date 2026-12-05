"""Meeting / lecture recorder: record the microphone, transcribe offline with faster-whisper,
then let the local AI write notes and find action items."""
import json
import re
import logging
import math
import threading
import time
import wave
from array import array
from datetime import datetime

from database import DATA_DIR, get_connection

log = logging.getLogger("satvex.recorder")
REC_DIR = DATA_DIR / "recordings"
RATE = 16000  # Whisper works at 16 kHz mono


class RecorderError(Exception):
    pass


def _rms(data):
    """Loudness of a block of 16-bit samples, scaled to 0..1."""
    samples = array("h", data)
    if not samples:
        return 0.0
    return min(1.0, math.sqrt(sum(s * s for s in samples[::8]) / len(samples[::8])) / 8000)


class Recorder:
    """Records on a background thread until stop() is called. ``level`` (0-1) shows the input volume."""

    def __init__(self, device_index=None):
        self.device_index = device_index
        self._stop = threading.Event()
        self._frames = []
        self._thread = None
        self.level = 0.0
        self.started = None
        self.error = None

    def start(self):
        try:
            import pyaudio
        except ImportError:
            raise RecorderError("Microphone support (PyAudio) is not installed. Run Install_Voice_Input.bat.") from None
        self._pa = pyaudio.PyAudio()
        try:
            self._stream = self._pa.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True,
                                         input_device_index=self.device_index, frames_per_buffer=1024)
        except Exception as exc:
            self._pa.terminate()
            raise RecorderError(f"The microphone could not be opened ({exc}). Pick another one in Settings.") from None
        self.started = time.time()
        self._thread = threading.Thread(target=self._run, name="satvex-recorder", daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                data = self._stream.read(1024, exception_on_overflow=False)
            except Exception as exc:
                self.error = str(exc)
                break
            self._frames.append(data)
            self.level = _rms(data)

    def elapsed(self):
        return time.time() - self.started if self.started else 0.0

    def stop(self, title=None):
        """Stop and save the WAV file. Returns the new recording id."""
        seconds = self.elapsed()
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        try:
            self._stream.stop_stream()
            self._stream.close()
        finally:
            self._pa.terminate()
        REC_DIR.mkdir(parents=True, exist_ok=True)
        path = REC_DIR / f"{datetime.now():%Y%m%d_%H%M%S}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(b"".join(self._frames))
        title = (title or "").strip() or f"Recording {datetime.now():%d %b %Y %H:%M}"
        with get_connection() as c:
            return c.execute("INSERT INTO recordings(title, filename, seconds) VALUES(?,?,?)",
                             (title, path.name, round(seconds, 1))).lastrowid


# --------------------------------------------------------------------------- storage
def get_recording(rec_id):
    with get_connection() as c:
        r = c.execute("SELECT * FROM recordings WHERE id=?", (rec_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["path"] = REC_DIR / d["filename"]
    return d


def list_recordings():
    with get_connection() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM recordings ORDER BY id DESC")]
    for d in rows:
        d["path"] = REC_DIR / d["filename"]
    return rows


def update_recording(rec_id, **fields):
    allowed = {k: v for k, v in fields.items() if k in ("title", "transcript", "summary")}
    if not allowed:
        return
    with get_connection() as c:
        c.execute("UPDATE recordings SET " + ", ".join(f"{k}=?" for k in allowed) + " WHERE id=?",
                  (*allowed.values(), rec_id))


def delete_recording(rec_id):
    rec = get_recording(rec_id)
    if rec:
        try:
            rec["path"].unlink(missing_ok=True)
        except OSError:
            pass
    with get_connection() as c:
        c.execute("DELETE FROM recordings WHERE id=?", (rec_id,))


# --------------------------------------------------------------------------- transcription
def load_wav(path):
    """Read a 16-bit PCM WAV as 16 kHz mono float32 samples (what Whisper expects), without ffmpeg/av."""
    import numpy as np
    with wave.open(str(path), "rb") as w:
        channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        data = w.readframes(w.getnframes())
    if width != 2:
        raise RecorderError("Only 16-bit WAV recordings are supported.")
    samples = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != RATE and len(samples):  # simple linear resampling
        target = int(len(samples) * RATE / rate)
        samples = np.interp(np.linspace(0, len(samples) - 1, target), np.arange(len(samples)), samples)
    return samples.astype(np.float32)


def transcribe_file(path, model_name="base", progress=None, cancel=None):
    """Offline speech-to-text for a whole recording. progress(fraction 0..1)."""
    from features.voice import _get_whisper, whisper_available
    if not whisper_available():
        raise RecorderError("Offline transcription needs faster-whisper. Run Install_Voice_Input.bat and answer Y.")
    model = _get_whisper(model_name)
    segments, info = model.transcribe(load_wav(path), beam_size=1, vad_filter=True)
    total = max(1.0, float(getattr(info, "duration", 0) or 1))
    parts = []
    for seg in segments:
        if cancel is not None and cancel.is_set():
            break
        parts.append(f"[{int(seg.start // 60):02d}:{int(seg.start % 60):02d}] {seg.text.strip()}")
        if progress:
            progress(min(1.0, seg.end / total))
    return "\n".join(parts)


# --------------------------------------------------------------------------- AI notes
NOTES_SYSTEM = ("You turn a transcript of a lecture or meeting into clear study/meeting notes in Markdown: "
                "a one-paragraph **Summary**, then **Key points** as bullets, then **Decisions / important facts** "
                "if any. Be faithful to the transcript and don't invent content.")
ACTIONS_SYSTEM = ("Extract concrete action items (things someone must do: assignments, deadlines, follow-ups) "
                  "from this transcript. Return ONLY JSON: {\"actions\": [{\"title\": short task, "
                  "\"when\": the deadline words exactly as spoken (e.g. \"next Monday\", \"Friday\", \"tomorrow\", "
                  "\"24 December\") or \"\"}]}. Do not calculate dates. Return an empty list if there are none.")


def _chat(system, text, json_mode=False, max_tokens=900):
    from ai import assistant
    kwargs = {"format": "json"} if json_mode else {}
    options = {**assistant._options(temperature=0.2), "num_predict": max_tokens}  # stop runaway output
    resp = assistant._client().chat(model=assistant.model_name(), options=options,
                                    messages=[{"role": "system", "content": system},
                                              {"role": "user", "content": text}], **kwargs)
    return resp["message"]["content"] if isinstance(resp, dict) else resp.message.content


def make_notes(transcript):
    """Markdown notes. Long transcripts are summarised in parts first (map-reduce)."""
    text = transcript.strip()
    if not text:
        raise RecorderError("The transcript is empty.")
    if len(text) > 14000:
        parts = [text[i:i + 12000] for i in range(0, len(text), 12000)]
        text = "\n\n".join(_chat("Summarise this part of a transcript as detailed bullet points.", p) for p in parts)
    return _chat(NOTES_SYSTEM, text).strip()


def resolve_deadline(words, now=None):
    """Turn spoken deadline words ("next Monday", "Friday", "24 December") into YYYY-MM-DD, or ""."""
    from ai.timeparse import parse_date
    words = re.sub(r"^(?:by|on|before|due|until)\s+", "", (words or "").strip(), flags=re.I)
    words = re.sub(r"^the\s+", "", words, flags=re.I)
    if not words:
        return ""
    d = parse_date(words, now)
    if d:
        return d.isoformat()
    now = now or datetime.now()
    for fmt in ("%d %B", "%B %d", "%d %b", "%b %d"):  # "24 December", "December 24"
        try:
            plain = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", words)
            d = datetime.strptime(f"{plain} {now.year}", fmt + " %Y").date()  # give the year explicitly
            return (d if d >= now.date() else d.replace(year=now.year + 1)).isoformat()
        except ValueError:
            continue
    return ""


def find_actions(transcript, now=None):
    """Action items with deadlines. The model only copies the spoken words; SATVEX's parser makes the dates."""
    raw = _chat(ACTIONS_SYSTEM, transcript[-14000:], json_mode=True)
    try:
        items = json.loads(raw).get("actions", [])
    except (ValueError, AttributeError):
        return []
    result = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and str(it.get("title", "")).strip():
            result.append({"title": str(it["title"]).strip()[:120],
                           "deadline": resolve_deadline(str(it.get("when") or it.get("deadline") or ""), now)})
    return result[:15]
