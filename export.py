"""Exporta a leitura de um documento inteiro para MP3, em segundo plano (pasta dados/exportacoes)."""
import io
import os
import re
import threading
import time
import uuid
import wave

GAP_SENTENCE_MS, GAP_PARAGRAPH_MS = 120, 450
BITRATE = 64          # kbps, mono: bom para voz e arquivo pequeno (~30 MB por 1 h)
KEEP_FILES = 3
MAX_SEGMENTS = 60000


class ExportError(Exception):
    pass


def mp3_available() -> bool:
    try:
        import lameenc  # noqa: F401
        return True
    except ImportError:
        return False


def read_wav(data: bytes) -> tuple[int, bytes]:
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ExportError("Formato de áudio inesperado do sintetizador.")
        return w.getframerate(), w.readframes(w.getnframes())


def safe_filename(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title or "").strip(" .")
    return (re.sub(r"\s+", " ", name)[:80] or "leitura") + ".mp3"


class Job:
    def __init__(self, segments, voice, speed, title, path):
        self.id = uuid.uuid4().hex[:12]
        self.segments, self.voice, self.speed, self.title, self.path = segments, voice, speed, title, path
        self.state = "running"      # running | done | error | cancelled
        self.done = 0
        self.error = None
        self.started = time.time()
        self.finished = None
        self.audio_seconds = 0.0
        self.cancel = threading.Event()

    def info(self) -> dict:
        total = len(self.segments)
        eta = None
        if self.state == "running" and self.done:
            eta = (time.time() - self.started) / self.done * (total - self.done)
        return {"id": self.id, "state": self.state, "done": self.done, "total": total, "error": self.error,
                "eta": eta, "title": self.title, "filename": safe_filename(self.title),
                "duration": round(self.audio_seconds), "voice": self.voice}


class ExportManager:
    def __init__(self, engine, folder: str):
        self.engine = engine
        self.dir = folder
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def running(self) -> Job | None:
        return next((j for j in self.jobs.values() if j.state == "running"), None)

    def start(self, segments: list[dict], voice: str, speed: float, title: str) -> Job:
        if not mp3_available():
            raise ExportError("Exportar MP3 precisa do pacote 'lameenc'. Rode com internet: .venv\\Scripts\\pip install lameenc")
        segs = [{"text": str(s.get("text", "")).strip(), "last": bool(s.get("last"))}
                for s in segments if isinstance(s, dict) and str(s.get("text", "")).strip()]
        if not segs:
            raise ExportError("Nada para exportar.")
        if len(segs) > MAX_SEGMENTS:
            raise ExportError("Documento grande demais para exportar de uma vez.")
        with self._lock:
            if self.running():
                raise ExportError("Já existe uma exportação em andamento. Cancele ou espere terminar.")
            os.makedirs(self.dir, exist_ok=True)
            self._cleanup()
            job = Job(segs, voice, speed, title, "")
            job.path = os.path.join(self.dir, job.id + ".mp3")
            self.jobs[job.id] = job
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def _cleanup(self):
        finished = sorted((j for j in self.jobs.values() if j.state != "running"), key=lambda j: j.started)
        for j in finished[:max(0, len(finished) - (KEEP_FILES - 1))]:
            self.jobs.pop(j.id, None)
            try:
                os.remove(j.path)
            except OSError:
                pass

    def _run(self, job: Job):
        import lameenc
        part = job.path + ".part"
        enc, rate = None, None
        try:
            with open(part, "wb") as f:
                for seg in job.segments:
                    if job.cancel.is_set():
                        break
                    sr, pcm = read_wav(self.engine.synthesize(seg["text"], job.voice, job.speed, cache=False))
                    if enc is None:
                        rate = sr
                        enc = lameenc.Encoder()
                        enc.set_bit_rate(BITRATE)
                        enc.set_in_sample_rate(sr)
                        enc.set_channels(1)
                        enc.set_quality(2)
                    gap = GAP_PARAGRAPH_MS if seg["last"] else GAP_SENTENCE_MS
                    silence = b"\x00\x00" * int(rate * gap / 1000)
                    f.write(enc.encode(pcm + silence))
                    job.audio_seconds += (len(pcm) + len(silence)) / 2 / rate
                    job.done += 1
                if enc is not None:
                    f.write(enc.flush())
            if job.cancel.is_set():
                job.state = "cancelled"
                os.remove(part)
            else:
                os.replace(part, job.path)
                job.state = "done"
        except Exception as e:  # noqa: BLE001
            job.state = "error"
            job.error = str(e) or "Falha ao gerar o MP3."
            try:
                os.remove(part)
            except OSError:
                pass
        finally:
            job.finished = time.time()
