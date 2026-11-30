"""Biblioteca local: guarda os documentos abertos e a posição de leitura de cada um (pasta dados/biblioteca)."""
import hashlib
import json
import os
import re
import threading
import time

MAX_DOCS = 50
_ID = re.compile(r"^[0-9a-f]{16}$")


class Library:
    def __init__(self, folder: str, max_docs: int = MAX_DOCS):
        self.dir = folder
        self.max_docs = max_docs
        self._lock = threading.Lock()
        self._index_path = os.path.join(folder, "indice.json")

    # ------------------------------------------------------------ util
    @staticmethod
    def doc_id(doc: dict) -> str:
        raw = json.dumps(doc.get("paragraphs", []), ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    @staticmethod
    def valid_id(doc_id: str) -> bool:
        return bool(_ID.match(doc_id or ""))

    def _path(self, doc_id: str) -> str:
        return os.path.join(self.dir, doc_id + ".json")

    def _read_index(self) -> dict:
        try:
            with open(self._index_path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_json(self, path: str, data) -> None:
        os.makedirs(self.dir, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)

    # ------------------------------------------------------------ API
    def save(self, doc: dict) -> dict:
        """Guarda o documento (ou só atualiza a data se já existir). Devolve os metadados com id e progresso."""
        doc_id = self.doc_id(doc)
        total = doc.get("stats", {}).get("sentences", 0)
        with self._lock:
            index = self._read_index()
            meta = index.get(doc_id) or {"id": doc_id, "title": doc.get("title") or "Documento", "idx": 0,
                                         "total": total, "added": time.time()}
            meta["title"] = doc.get("title") or meta["title"]
            meta["pages"] = doc.get("stats", {}).get("pages")
            meta["opened"] = time.time()
            if not os.path.exists(self._path(doc_id)):
                self._write_json(self._path(doc_id), {k: v for k, v in doc.items() if k not in ("id", "progress")})
            index[doc_id] = meta
            for old in sorted(index.values(), key=lambda m: m.get("opened", 0))[:max(0, len(index) - self.max_docs)]:
                index.pop(old["id"], None)
                try:
                    os.remove(self._path(old["id"]))
                except OSError:
                    pass
            self._write_json(self._index_path, index)
            return dict(meta)

    def list(self) -> list[dict]:
        with self._lock:
            index = self._read_index()
        return sorted(index.values(), key=lambda m: m.get("opened", 0), reverse=True)

    def get(self, doc_id: str) -> dict | None:
        if not self.valid_id(doc_id):
            return None
        with self._lock:
            meta = self._read_index().get(doc_id)
            if not meta:
                return None
            try:
                with open(self._path(doc_id), encoding="utf-8") as f:
                    doc = json.load(f)
            except (OSError, ValueError):
                return None
        doc["id"] = doc_id
        doc["progress"] = {"idx": meta.get("idx", 0), "total": meta.get("total", 0)}
        return doc

    def open(self, doc_id: str) -> dict | None:
        """Como get(), mas marca o documento como aberto agora (sobe na lista de recentes)."""
        doc = self.get(doc_id)
        if doc:
            with self._lock:
                index = self._read_index()
                if doc_id in index:
                    index[doc_id]["opened"] = time.time()
                    self._write_json(self._index_path, index)
        return doc

    def set_progress(self, doc_id: str, idx: int) -> bool:
        if not self.valid_id(doc_id):
            return False
        with self._lock:
            index = self._read_index()
            meta = index.get(doc_id)
            if not meta:
                return False
            meta["idx"] = max(0, min(int(idx), max(0, meta.get("total", 1) - 1)))
            meta["opened"] = time.time()
            self._write_json(self._index_path, index)
            return True

    def delete(self, doc_id: str) -> bool:
        if not self.valid_id(doc_id):
            return False
        with self._lock:
            index = self._read_index()
            if index.pop(doc_id, None) is None:
                return False
            self._write_json(self._index_path, index)
            try:
                os.remove(self._path(doc_id))
            except OSError:
                pass
            return True
