import asyncio
import os


class AudioPlayer:
    def __init__(self, cfg, logger):
        self.logger = logger.getChild("audio")
        self.wav_dir = cfg.get("wav_dir", "/WAV")
        self._current = None

    def _safe_path(self, filename):
        filename = os.path.basename(filename)
        return os.path.join(self.wav_dir, filename)

    async def play(self, filename):
        path = self._safe_path(filename)
        if not os.path.isfile(path):
            self.logger.warning("WAV not found: %s", path)
            return

        if self._current and self._current.returncode is None:
            self._current.terminate()
            await self._current.wait()

        self.logger.info("Playing WAV: %s", path)
        try:
            self._current = await asyncio.create_subprocess_exec("aplay", path)
        except FileNotFoundError:
            self.logger.warning("aplay not found; cannot play audio on this host")
