"""Install the verified official CPU-only Pocket TTS binary for Railway."""
import hashlib
import io
import platform
import tarfile
import urllib.request
from pathlib import Path

ASSETS = {
    "x86_64": ("x86_64", "9abff0aa138a804e44052952d8c3bdaae247fb267ca8f4b83fe178897d1a0559"),
    "aarch64": ("aarch64", "2b9a727bffd86ea6d73370d675cbd91a7db118f11b7f5a60343c2d5da12b187a"),
}
arch, checksum = ASSETS[platform.machine()]
url = f"https://github.com/kyutai-labs/pocket-tts/releases/download/v4.0.1/pocket-tts-3.3.0-{arch}-unknown-linux-gnu.tar.gz"
with urllib.request.urlopen(url, timeout=90) as response:
    data = response.read(20 * 1024 * 1024)
if hashlib.sha256(data).hexdigest() != checksum:
    raise RuntimeError("Pocket TTS release checksum mismatch")
with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
    member = next(m for m in archive.getmembers() if Path(m.name).name == "pocket-tts" and m.isfile())
    out = Path(".quippy-native/pocket-tts")
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(archive.extractfile(member).read())
    out.chmod(0o755)
print("Verified official Pocket TTS CPU executable installed")
