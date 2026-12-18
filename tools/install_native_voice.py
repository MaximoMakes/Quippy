"""Install the verified official CPU-only Pocket TTS binary."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from quippy.ai.native_voice import install

if __name__ == "__main__":
    install(Path(sys.argv[1] if len(sys.argv) > 1 else ".quippy-native/pocket-tts"))
    print("Verified official Pocket TTS CPU executable installed")
