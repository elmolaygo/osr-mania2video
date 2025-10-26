import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple, Optional
import subprocess
import json


class HitsoundMixer:
    def __init__(self, config):
        self.config = config
        self.hitsound_cache = {}

    def mix_hitsounds_with_audio(
        self,
        audio_path: str,
        replay_data: Dict[str, Any],
        beatmap_path: str = None,
        output_path: str = None,
    ) -> str:
        """Mix hitsounds with background audio"""
        try:
            if not audio_path or not os.path.exists(audio_path):
                return audio_path  # Return original if no audio

            # Create temp output file
            if not output_path:
                temp_dir = tempfile.gettempdir()
                output_path = os.path.join(
                    temp_dir, f"mixed_audio_{os.urandom(4).hex()}.wav"
                )

            # Get hitsound events from replay
            hitsound_events = self.extract_hitsound_events(replay_data, beatmap_path)

            if not hitsound_events:
                return audio_path  # No hitsounds to mix

            # Create hitsound mix
            hitsound_mix_path = self.create_hitsound_mix(
                hitsound_events, len(hitsound_events) * 1000
            )

            # Mix with background audio using FFmpeg
            self.mix_audio_files(audio_path, hitsound_mix_path, output_path)

            # Cleanup temporary hitsound file
            if hitsound_mix_path != audio_path:
                try:
                    os.remove(hitsound_mix_path)
                except:
                    pass

            return output_path

        except Exception as e:
            print(f"Error mixing hitsounds: {e}")
            return audio_path  # Fallback to original audio

    def extract_hitsound_events(
        self, replay_data: Dict[str, Any], beatmap_path: str = None
    ) -> List[Dict]:
        """Extract hitsound timing and type from replay data"""
        hitsound_events = []

        if not replay_data or "frames" not in replay_data:
            return hitsound_events

        # Analyze replay frames for key presses
        frames = replay_data["frames"]
        key_count = replay_data.get("key_count", 4)

        for i, frame in enumerate(frames):
            current_time = frame["time"]
            keys = frame.get("keys", 0)

            # Check if this frame has key presses
            if keys > 0:
                # Determine which keys are pressed
                for lane in range(key_count):
                    if keys & (1 << lane):
                        # This is a key press - add hitsound event
                        hitsound_events.append(
                            {
                                "time": current_time,
                                "lane": lane,
                                "type": "normal",  # Can be 'normal', 'whistle', 'finish', 'clap'
                                "volume": 0.8,
                            }
                        )

        return hitsound_events

    def create_hitsound_mix(
        self, hitsound_events: List[Dict], total_duration: int
    ) -> str:
        """Create an audio file containing only hitsounds"""
        try:
            # Create a silent base audio file
            temp_dir = tempfile.gettempdir()
            output_path = os.path.join(temp_dir, f"hitsounds_{os.urandom(4).hex()}.wav")

            # Create silent audio of sufficient length
            silent_cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"anullsrc=r=44100:cl=mono:d={total_duration/1000}",
                "-ac",
                "2",
                output_path,
            ]

            subprocess.run(silent_cmd, capture_output=True)

            # Load default hitsounds
            hitsounds = self.load_default_hitsounds()

            # Mix each hitsound event
            for event in hitsound_events:
                hitsound_file = self.get_hitsound_file(event["type"], hitsounds)
                if hitsound_file and os.path.exists(hitsound_file):
                    self.mix_single_hitsound(
                        output_path, hitsound_file, event["time"], event["volume"]
                    )

            return output_path

        except Exception as e:
            print(f"Error creating hitsound mix: {e}")
            return ""

    def load_default_hitsounds(self) -> Dict[str, str]:
        """Load default osu! hitsound files"""
        hitsounds = {}
        osu_path = self.config.get_osu_directory()

        if not osu_path:
            return hitsounds

        # Default hitsound files
        hitsound_files = {
            "normal": "normal-hitnormal.wav",
            "whistle": "normal-hitwhistle.wav",
            "finish": "normal-hitfinish.wav",
            "clap": "normal-hitclap.wav",
        }

        # Check default skin first
        default_skin = Path(osu_path) / "Skins" / "Default"
        for sound_type, filename in hitsound_files.items():
            sound_path = default_skin / filename
            if sound_path.exists():
                hitsounds[sound_type] = str(sound_path)

        # Fallback to programmatic hitsounds if default skin not found
        if not hitsounds:
            hitsounds = self.create_programmatic_hitsounds()

        return hitsounds

    def create_programmatic_hitsounds(self) -> Dict[str, str]:
        """Create simple hitsounds programmatically"""
        hitsounds = {}
        temp_dir = tempfile.gettempdir()

        # Create simple beep sounds for each hitsound type
        sound_definitions = {
            "normal": (1000, 0.1),  # freq, duration
            "whistle": (1500, 0.15),
            "finish": (800, 0.2),
            "clap": (1200, 0.08),
        }

        for sound_type, (freq, duration) in sound_definitions.items():
            output_path = os.path.join(temp_dir, f"{sound_type}_hitsound.wav")

            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={freq}:duration={duration}",
                "-ac",
                "2",
                output_path,
            ]

            try:
                subprocess.run(cmd, capture_output=True)
                if os.path.exists(output_path):
                    hitsounds[sound_type] = output_path
            except:
                continue

        return hitsounds

    def mix_single_hitsound(
        self,
        base_audio_path: str,
        hitsound_path: str,
        timestamp: int,
        volume: float = 1.0,
    ):
        """Mix a single hitsound into the base audio at specific timestamp"""
        try:
            temp_path = base_audio_path + ".temp.wav"

            # Mix using FFmpeg
            cmd = [
                "ffmpeg",
                "-y",
                "-i",
                base_audio_path,
                "-i",
                hitsound_path,
                "-filter_complex",
                f"[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=0,volume=1.0[out]",
                "-map",
                "[out]",
                "-ss",
                "0",
                "-t",
                "600",  # 10 minutes max
                temp_path,
            ]

            # Adjust volume and timing
            if volume != 1.0:
                cmd[4] = f"[0:a][1:a]amix=inputs=2:duration=first,volume=1.0[out]"

            result = subprocess.run(cmd, capture_output=True)

            if result.returncode == 0 and os.path.exists(temp_path):
                os.replace(temp_path, base_audio_path)

        except Exception as e:
            print(f"Error mixing single hitsound: {e}")

    def mix_audio_files(
        self, background_path: str, hitsound_path: str, output_path: str
    ):
        """Mix background audio with hitsounds"""
        try:
            cmd = [
                "ffmpeg",
                "-y",
                "-i",
                background_path,
                "-i",
                hitsound_path,
                "-filter_complex",
                "[0:a][1:a]amix=inputs=2:duration=longest,volume=2.0[out]",
                "-map",
                "[out]",
                output_path,
            ]

            subprocess.run(cmd, capture_output=True)

        except Exception as e:
            print(f"Error mixing audio files: {e}")
