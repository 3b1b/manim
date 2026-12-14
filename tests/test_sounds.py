import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import av
import numpy as np

from phanimlib.scene.scene_file_writer import SceneFileWriter
from phanimlib.utils.sounds import AudioSegment


def _write_wav(path: str | Path, samples: np.ndarray, frame_rate: int) -> None:
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[None, :]
    pcm16 = np.round(np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(os.fspath(path), "wb") as wf:
        wf.setnchannels(arr.shape[0])
        wf.setsampwidth(2)
        wf.setframerate(frame_rate)
        wf.writeframes(np.ascontiguousarray(pcm16.T).tobytes())


class DummyScene:
    start_at_animation_number = None
    end_at_animation_number = None
    num_plays = 0

    def __str__(self) -> str:
        return "DummyScene"


class AudioSegmentTests(unittest.TestCase):
    def test_from_file_and_export_roundtrip_wav(self):
        rate = 22050
        t = np.linspace(0, 0.25, int(rate * 0.25), endpoint=False)
        tone = 0.5 * np.sin(2 * np.pi * 440 * t)

        with tempfile.TemporaryDirectory() as tmpdir:
            src = Path(tmpdir) / "tone.wav"
            dst = Path(tmpdir) / "out.wav"
            _write_wav(src, tone, rate)

            seg = AudioSegment.from_file(src)
            self.assertEqual(seg.frame_rate, rate)
            self.assertEqual(seg.channels, 1)
            self.assertAlmostEqual(seg.duration_seconds, 0.25, places=3)

            seg.export(dst)
            reloaded = AudioSegment.from_file(dst)
            np.testing.assert_allclose(reloaded.samples, seg.samples, atol=1e-4)

    def test_from_file_decodes_encoded_audio(self):
        rate = 44100
        t = np.linspace(0, 0.2, int(rate * 0.2), endpoint=False, dtype=np.float32)
        stereo = np.vstack([0.3 * np.sin(2 * np.pi * 440 * t), 0.3 * np.cos(2 * np.pi * 440 * t)])

        with tempfile.TemporaryDirectory() as tmpdir:
            mp3_path = Path(tmpdir) / "tone.mp3"
            with av.open(os.fspath(mp3_path), mode="w") as container:
                stream = container.add_stream("mp3", rate=rate, layout="stereo")
                frame = av.AudioFrame.from_ndarray(
                    np.ascontiguousarray(stereo),
                    format="fltp",
                    layout="stereo",
                )
                frame.sample_rate = rate
                for packet in stream.encode(frame):
                    container.mux(packet)
                for packet in stream.encode(None):
                    container.mux(packet)

            seg = AudioSegment.from_file(mp3_path)
            self.assertEqual(seg.channels, 2)
            self.assertEqual(seg.frame_rate, rate)
            self.assertGreater(seg.duration_seconds, 0.15)

    def test_gain_and_overlay_with_ducking(self):
        bg = AudioSegment(np.full((1, 4000), 0.4, dtype=np.float32), frame_rate=8000)
        fg = AudioSegment(np.full((1, 800), 0.2, dtype=np.float32), frame_rate=8000)

        quiet_fg = fg.apply_gain(-6.0206)
        self.assertAlmostEqual(float(quiet_fg.samples[0, 0]), 0.1, places=3)

        mixed = bg.overlay(quiet_fg, position=100, gain_during_overlay=-6.0206)
        # Before overlay (sample 0..799) stays at 0.4
        np.testing.assert_allclose(mixed.samples[0, :800], 0.4, atol=1e-5)
        # During overlay (sample 800..1599): 0.4 * 0.5 + 0.1 = 0.3
        np.testing.assert_allclose(mixed.samples[0, 800:1600], 0.3, atol=1e-3)
        # After overlay (sample 1600..3999) stays at 0.4
        np.testing.assert_allclose(mixed.samples[0, 1600:], 0.4, atol=1e-5)

    def test_sync_resamples_mismatched_rates_and_channels(self):
        mono_22k = AudioSegment(np.full((1, 2205), 0.25, dtype=np.float32), frame_rate=22050)
        stereo_44k = AudioSegment(np.full((2, 4410), 0.25, dtype=np.float32), frame_rate=44100)

        mixed = stereo_44k.overlay(mono_22k, position=0)
        self.assertEqual(mixed.frame_rate, 44100)
        self.assertEqual(mixed.channels, 2)
        self.assertAlmostEqual(mixed.duration_seconds, 0.1, places=3)

    def test_scene_file_writer_add_sound(self):
        rate = 16000
        samples = np.full((1, int(rate * 0.2)), 0.2, dtype=np.float32)

        with tempfile.TemporaryDirectory() as tmpdir:
            sound_path = Path(tmpdir) / "beep.wav"
            _write_wav(sound_path, samples, rate)

            writer = SceneFileWriter(
                DummyScene(),
                output_directory=tmpdir,
                file_name="test_scene",
            )
            writer.add_sound(str(sound_path), time=0.5, gain=-6.0206)
            self.assertTrue(writer.includes_sound)
            self.assertGreaterEqual(writer.audio_segment.duration_seconds, 1.0)
            self.assertEqual(writer.audio_segment.frame_rate, rate)

            with self.assertRaises(Exception):
                writer.add_audio_segment(AudioSegment.silent(100), time=-0.1)

    def test_no_runtime_dependency_on_pydub_audioop_or_setuptools(self):
        blocked = {
            "pydub": None,
            "audioop": None,
            "pkg_resources": None,
            "setuptools": None,
        }
        with patch.dict(sys.modules, blocked):
            # Re-verify AudioSegment operations without pydub/audioop/setuptools.
            seg = AudioSegment.silent(200, frame_rate=16000)
            out = seg.append(AudioSegment.silent(100, frame_rate=16000), crossfade=0)
            self.assertAlmostEqual(out.duration_seconds, 0.3, places=3)


if __name__ == "__main__":
    unittest.main()
