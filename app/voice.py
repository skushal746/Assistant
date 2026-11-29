import io
import os
import tempfile


class SpeechToText:
    """Local speech-to-text with faster-whisper. The model loads on first use."""

    def __init__(self, model_size: str):
        self._model_size = model_size
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(self._model_size, device="auto", compute_type="int8")
        return self._model

    def transcribe(self, audio_bytes: bytes, suffix: str = ".webm") -> str:
        # faster-whisper decodes via PyAV; a file on disk is the most portable input.
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(audio_bytes)
            path = tmp.name
        try:
            segments, _info = self._load().transcribe(path, vad_filter=True)
            return " ".join(seg.text.strip() for seg in segments).strip()
        finally:
            os.unlink(path)


class TextToSpeech:
    """Text-to-speech with gTTS (needs network access). Returns MP3 bytes."""

    def __init__(self, lang: str):
        self.lang = lang

    def synthesize(self, text: str) -> bytes:
        from gtts import gTTS

        buf = io.BytesIO()
        gTTS(text=text, lang=self.lang).write_to_fp(buf)
        return buf.getvalue()
