from __future__ import annotations

import os
import platform
import subprocess
import threading
import wave

import av
import numpy as np

from phanimlib.utils.directories import get_sound_dir
from phanimlib.utils.file_ops import find_file

__all__ = ["get_full_sound_file_path", "play_sound"]


def _layout_for_channels(channels: int) -> str:
    if channels == 1:
        return "mono"
    if channels == 2:
        return "stereo"
    return f"{channels}c"


class AudioSegment:
    """Lightweight PCM audio buffer backed by NumPy and PyAV."""

    def __init__(self, samples: np.ndarray, frame_rate: int):
        arr = np.asarray(samples, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[None, :]
        elif arr.ndim != 2:
            raise ValueError(f"Expected 1D or 2D audio samples, got shape {arr.shape}")
        self.samples: np.ndarray = arr
        self.frame_rate: int = int(frame_rate)

    @property
    def channels(self) -> int:
        return self.samples.shape[0]

    @property
    def duration_seconds(self) -> float:
        if self.frame_rate <= 0:
            return 0.0
        return self.samples.shape[1] / self.frame_rate

    def __len__(self) -> int:
        return int(round(self.duration_seconds * 1000))

    @classmethod
    def silent(
        cls,
        duration: float = 1000,
        frame_rate: int = 11025,
        channels: int = 1,
    ) -> AudioSegment:
        num_samples = max(0, int(frame_rate * (duration / 1000.0)))
        return cls(np.zeros((channels, num_samples), dtype=np.float32), frame_rate)

    @classmethod
    def from_file(cls, file_path: str | os.PathLike) -> AudioSegment:
        with av.open(os.fspath(file_path)) as container:
            if not container.streams.audio:
                raise ValueError(f"No audio stream found in {file_path}")
            stream = container.streams.audio[0]
            rate = stream.rate or 44100
            layout = stream.layout or _layout_for_channels(stream.channels or 2)
            resampler = av.AudioResampler(format="fltp", layout=layout, rate=rate)
            chunks = []
            for frame in container.decode(stream):
                for resampled in resampler.resample(frame):
                    chunks.append(resampled.to_ndarray())
            for resampled in resampler.resample(None):
                chunks.append(resampled.to_ndarray())
            if chunks:
                samples = np.concatenate(chunks, axis=1)
            else:
                channels = stream.channels or 1
                samples = np.zeros((channels, 0), dtype=np.float32)
            return cls(samples, rate)

    def _resample(self, target_rate: int, target_channels: int) -> AudioSegment:
        if self.frame_rate == target_rate and self.channels == target_channels:
            return self
        if self.samples.shape[1] == 0 or not np.any(self.samples):
            num_samples = int(round(self.samples.shape[1] * target_rate / self.frame_rate))
            return AudioSegment(
                np.zeros((target_channels, num_samples), dtype=np.float32),
                target_rate,
            )

        samples = self.samples
        src_channels = self.channels
        if src_channels == 1 and target_channels == 2:
            # Duplicate mono to both channels without -3 dB pan attenuation.
            samples = np.repeat(samples, 2, axis=0)
            src_channels = 2

        if src_channels != target_channels or self.frame_rate != target_rate:
            src_layout = _layout_for_channels(src_channels)
            dst_layout = _layout_for_channels(target_channels)
            frame = av.AudioFrame.from_ndarray(
                np.ascontiguousarray(samples, dtype=np.float32),
                format="fltp",
                layout=src_layout,
            )
            frame.sample_rate = self.frame_rate
            resampler = av.AudioResampler(
                format="fltp",
                layout=dst_layout,
                rate=target_rate,
            )
            chunks = [rf.to_ndarray() for rf in resampler.resample(frame)]
            chunks.extend(rf.to_ndarray() for rf in resampler.resample(None))
            samples = (
                np.concatenate(chunks, axis=1)
                if chunks
                else np.zeros((target_channels, 0), dtype=np.float32)
            )

        return AudioSegment(samples, target_rate)

    @classmethod
    def _sync(cls, seg1: AudioSegment, seg2: AudioSegment) -> tuple[AudioSegment, AudioSegment]:
        target_rate = max(seg1.frame_rate, seg2.frame_rate)
        target_channels = max(seg1.channels, seg2.channels)
        return (
            seg1._resample(target_rate, target_channels),
            seg2._resample(target_rate, target_channels),
        )

    def apply_gain(self, volume_change: float) -> AudioSegment:
        factor = np.float32(10.0 ** (float(volume_change) / 20.0))
        return AudioSegment(self.samples * factor, self.frame_rate)

    def append(self, seg: AudioSegment, crossfade: int = 0) -> AudioSegment:
        s1, s2 = self._sync(self, seg)
        if crossfade <= 0:
            return AudioSegment(np.concatenate([s1.samples, s2.samples], axis=1), s1.frame_rate)

        fade_samples = int(round(crossfade * s1.frame_rate / 1000.0))
        if fade_samples > s1.samples.shape[1] or fade_samples > s2.samples.shape[1]:
            raise ValueError("Crossfade duration exceeds segment length")
        fade_out = np.linspace(1.0, 0.0, fade_samples, dtype=np.float32)[None, :]
        fade_in = 1.0 - fade_out
        cross = s1.samples[:, -fade_samples:] * fade_out + s2.samples[:, :fade_samples] * fade_in
        combined = np.concatenate(
            [s1.samples[:, :-fade_samples], cross, s2.samples[:, fade_samples:]],
            axis=1,
        )
        return AudioSegment(combined, s1.frame_rate)

    def overlay(
        self,
        seg: AudioSegment,
        position: int = 0,
        gain_during_overlay: float | None = None,
    ) -> AudioSegment:
        s1, s2 = self._sync(self, seg)
        start = max(0, int(round(position * s1.frame_rate / 1000.0)))
        n1 = s1.samples.shape[1]
        n2 = s2.samples.shape[1]
        out = s1.samples.copy()
        if start < n1 and n2 > 0:
            end = min(n1, start + n2)
            count = end - start
            if gain_during_overlay:
                factor = np.float32(10.0 ** (float(gain_during_overlay) / 20.0))
                out[:, start:end] *= factor
            out[:, start:end] += s2.samples[:, :count]
        return AudioSegment(out, s1.frame_rate)

    def export(
        self,
        out_f: str | os.PathLike,
        format: str = "wav",
        bitrate: str | None = None,
    ) -> None:
        if format.lower() != "wav":
            raise ValueError(f"Unsupported export format: {format!r}")
        pcm = np.clip(self.samples, -1.0, 1.0)
        pcm16 = np.round(pcm * 32767.0).astype("<i2")
        interleaved = np.ascontiguousarray(pcm16.T)
        with wave.open(os.fspath(out_f), "wb") as wav_file:
            wav_file.setnchannels(self.channels)
            wav_file.setsampwidth(2)
            wav_file.setframerate(self.frame_rate)
            wav_file.writeframes(interleaved.tobytes())


class TimelineAudioPlayer:
    """Stream a mixed scene soundtrack, with its playhead controlled by the timeline."""

    def __init__(self, segment: AudioSegment):
        import sounddevice as sd

        self.segment = segment._resample(44100, 2)
        self._position = 0
        self._playing = False
        self._lock = threading.Lock()
        self._stream = sd.OutputStream(
            samplerate=self.segment.frame_rate,
            channels=self.segment.channels,
            dtype="float32",
            callback=self._callback,
        )
        self._stream.start()

    def _callback(self, outdata, frames, _time_info, _status):
        outdata.fill(0)
        with self._lock:
            if not self._playing:
                return
            start = self._position
            end = min(start + frames, self.segment.samples.shape[1])
            if end > start:
                outdata[:end - start] = self.segment.samples[:, start:end].T
                self._position = end
            if end < start + frames:
                self._playing = False

    def set_position(self, time_seconds: float, playing: bool) -> None:
        position = int(np.clip(time_seconds, 0, self.segment.duration_seconds) * self.segment.frame_rate)
        with self._lock:
            self._position = position
            self._playing = bool(playing and position < self.segment.samples.shape[1])

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()


def get_full_sound_file_path(sound_file_name: str) -> str:
    return find_file(
        sound_file_name,
        directories=[get_sound_dir()],
        extensions=[".wav", ".mp3", ""]
    )


def play_sound(sound_file):
    """Play a sound file using the system's audio player"""
    full_path = get_full_sound_file_path(sound_file)
    system = platform.system()

    if system == "Windows":
        # Windows
        subprocess.Popen(
            ["powershell", "-c", f"(New-Object Media.SoundPlayer '{full_path}').PlaySync()"],
            shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    elif system == "Darwin":
        # macOS
        subprocess.Popen(
            ["afplay", full_path],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    else:
        subprocess.Popen(
            ["aplay", full_path],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
