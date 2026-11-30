import io, os, tarfile, threading, http.server, functools
import pytest
import baixar_modelos as bm


def fake_piper_archive(name):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as t:
        for rel, data in {f"{name}/pt_BR-x-medium.onnx": b"ONNX", f"{name}/tokens.txt": b"a 1\n",
                          f"{name}/espeak-ng-data/pt_dict": b"dict", f"{name}/MODEL_CARD": b"CC0"}.items():
            ti = tarfile.TarInfo(rel); ti.size = len(data); t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture()
def server(tmp_path):
    root = tmp_path / "srv"; root.mkdir()
    (root / "vits-piper-pt_BR-cadu-medium.tar.bz2").write_bytes(fake_piper_archive("vits-piper-pt_BR-cadu-medium"))
    (root / "kokoro-v1.0.int8.onnx").write_bytes(b"K" * 100)
    (root / "voices-v1.0.bin").write_bytes(b"V" * 50)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_install_piper_layout(tmp_path, server):
    bm.install_piper("cadu", str(tmp_path), base_url=server, log=lambda *_: None)
    assert (tmp_path / "piper" / "cadu" / "model.onnx").read_bytes() == b"ONNX"
    assert (tmp_path / "piper" / "cadu" / "tokens.txt").exists()
    assert (tmp_path / "piper" / "espeak-ng-data" / "pt_dict").exists()


def test_install_kokoro_and_skip_existing(tmp_path, server):
    bm.install_kokoro(str(tmp_path), base_url=server, log=lambda *_: None)
    assert (tmp_path / "voices-v1.0.bin").read_bytes() == b"V" * 50
    mtime = (tmp_path / "voices-v1.0.bin").stat().st_mtime_ns
    bm.install_kokoro(str(tmp_path), base_url="http://127.0.0.1:1", log=lambda *_: None)  # não baixa de novo
    assert (tmp_path / "voices-v1.0.bin").stat().st_mtime_ns == mtime


def test_failed_download_leaves_no_partial_file(tmp_path):
    with pytest.raises(bm.DownloadError):
        bm.install_kokoro(str(tmp_path), base_url="http://127.0.0.1:1", log=lambda *_: None)
    assert not [p for p in tmp_path.iterdir() if p.suffix in (".onnx", ".bin", ".part")]


def test_tar_path_traversal_blocked(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as t:
        ti = tarfile.TarInfo("../evil.txt"); ti.size = 1; t.addfile(ti, io.BytesIO(b"x"))
    p = tmp_path / "evil.tar.bz2"; p.write_bytes(buf.getvalue())
    with pytest.raises(bm.DownloadError):
        bm.safe_extract(str(p), str(tmp_path / "out"))
    assert not (tmp_path / "evil.txt").exists()
