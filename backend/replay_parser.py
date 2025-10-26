import struct
import lzma
import json
from typing import Dict, List, Any, Optional
from pathlib import Path


class OsuManiaReplayParser:
    def __init__(self):
        self.replay_data = {}

    def parse_replay_file(self, replay_path: str) -> Dict[str, Any]:
        """Parse an .osr replay file"""
        try:
            with open(replay_path, "rb") as f:
                # Read game mode and version
                game_mode = self.read_byte(f)
                game_version = self.read_int(f)

                # Read beatmap hash and player name
                beatmap_hash = self.read_string(f)
                player_name = self.read_string(f)

                # Read replay hash and score info
                replay_hash = self.read_string(f)
                count_300 = self.read_short(f)
                count_100 = self.read_short(f)
                count_50 = self.read_short(f)
                count_geki = self.read_short(f)
                count_katu = self.read_short(f)
                count_miss = self.read_short(f)

                # Read score and max combo
                total_score = self.read_int(f)
                max_combo = self.read_short(f)
                perfect_combo = self.read_byte(f)  # 1 = perfect, 0 = not perfect

                # Read mods
                mods_bitmask = self.read_int(f)
                mods = self.parse_mods(mods_bitmask)

                # Read life bar (not used in mania)
                life_bar = self.read_string(f)

                # Read timestamp
                timestamp = self.read_long(f)

                # Read compressed replay data
                compressed_data_length = self.read_int(f)
                compressed_data = f.read(compressed_data_length)

                # Read online score ID
                online_score_id = self.read_int(f)

                # Decompress and parse replay frames
                replay_frames = self.parse_replay_data(compressed_data)

                # Calculate key count based on mods and other factors
                key_count = self.calculate_key_count(mods, beatmap_hash)

                return {
                    "game_mode": game_mode,
                    "game_version": game_version,
                    "beatmap_hash": beatmap_hash,
                    "player_name": player_name,
                    "replay_hash": replay_hash,
                    "score_info": {
                        "count_300": count_300,
                        "count_100": count_100,
                        "count_50": count_50,
                        "count_geki": count_geki,
                        "count_katu": count_katu,
                        "count_miss": count_miss,
                        "total_score": total_score,
                        "max_combo": max_combo,
                        "perfect_combo": bool(perfect_combo),
                    },
                    "mods": mods,
                    "timestamp": timestamp,
                    "online_score_id": online_score_id,
                    "key_count": key_count,
                    "frames": replay_frames,
                    "duration": self.calculate_duration(replay_frames),
                }

        except Exception as e:
            print(f"Error parsing replay file: {e}")
            return {}

    def parse_replay_data(self, compressed_data: bytes) -> List[Dict[str, Any]]:
        """Parse the compressed replay data into frames"""
        try:
            # Decompress the data
            decompressed_data = lzma.decompress(compressed_data)
            replay_string = decompressed_data.decode("utf-8")

            frames = []
            current_time = 0

            for line in replay_string.split(","):
                if not line:
                    continue

                parts = line.split("|")
                if len(parts) >= 3:
                    time_delta = int(parts[0])
                    mouse_x = float(parts[1])
                    mouse_y = float(parts[2])
                    keys = int(parts[3]) if len(parts) > 3 else 0

                    current_time += time_delta

                    # For mania, we only care about keys pressed
                    frame_data = {
                        "time": current_time,
                        "keys": keys,
                        "mouse_x": mouse_x,
                        "mouse_y": mouse_y,
                        "key_state": self.parse_key_state(keys),
                    }

                    frames.append(frame_data)

            return frames

        except Exception as e:
            print(f"Error parsing replay data: {e}")
            return []

    def parse_key_state(self, keys: int) -> Dict[str, bool]:
        """Parse key state for mania (4K, 5K, 6K, 7K, 8K, 9K)"""
        # osu!mania key mapping:
        # M1: Leftmost key (K1)
        # M2: Second key (K2)
        # K1: Third key (K3)
        # K2: Rightmost key (K4) for 4K
        # For more keys, additional mouse buttons are used

        key_state = {
            "K1": bool(keys & 1),  # Left mouse button (M1)
            "K2": bool(keys & 2),  # Right mouse button (M2)
            "K3": bool(keys & 4),  # Keyboard key 1 (K1)
            "K4": bool(keys & 8),  # Keyboard key 2 (K2)
            "K5": bool(keys & 16),  # Keyboard key 3 (K3 for 5K+)
            "K6": bool(keys & 32),  # Keyboard key 4 (K4 for 6K+)
            "K7": bool(keys & 64),  # Keyboard key 5 (K5 for 7K+)
            "K8": bool(keys & 128),  # Keyboard key 6 (K6 for 8K+)
            "K9": bool(keys & 256),  # Keyboard key 7 (K7 for 9K+)
            "smoke": bool(keys & 512),  # Smoke key
        }

        return key_state

    def calculate_key_count(self, mods: List[str], beatmap_hash: str) -> int:
        """Calculate the number of keys based on mods"""
        base_keys = 4  # Default to 4K

        # Check for key mods
        for mod in mods:
            if mod == "1K":
                return 1
            elif mod == "2K":
                return 2
            elif mod == "3K":
                return 3
            elif mod == "4K":
                return 4
            elif mod == "5K":
                return 5
            elif mod == "6K":
                return 6
            elif mod == "7K":
                return 7
            elif mod == "8K":
                return 8
            elif mod == "9K":
                return 9
            elif mod == "10K":
                return 10

        # If no key mods, try to determine from beatmap or use default
        # In practice, you might want to parse the .osu file to get the actual key count
        return base_keys

    def parse_mods(self, mods_bitmask: int) -> List[str]:
        """Parse mods bitmask into list of mod names"""
        mods = []

        mod_mapping = {
            1: "NF",  # No Fail
            2: "EZ",  # Easy
            4: "TD",  # Touch Device (unused)
            8: "HD",  # Hidden
            16: "HR",  # Hard Rock
            32: "SD",  # Sudden Death
            64: "DT",  # Double Time
            128: "RX",  # Relax
            256: "HT",  # Half Time
            512: "NC",  # Nightcore (uses DT bit)
            1024: "FL",  # Flashlight
            2048: "AU",  # Autoplay
            4096: "SO",  # Spun Out
            8192: "AP",  # Autopilot (uses RX bit)
            16384: "PF",  # Perfect (uses SD bit)
            32768: "4K",  # Key 4
            65536: "5K",  # Key 5
            131072: "6K",  # Key 6
            262144: "7K",  # Key 7
            524288: "8K",  # Key 8
            1048576: "9K",  # Key 9
            2097152: "10K",  # Key 10
            4194304: "1K",  # Key 1
            8388608: "2K",  # Key 2
            16777216: "3K",  # Key 3
        }

        # Handle special cases first
        if mods_bitmask & 512:  # NC (Nightcore)
            mods.append("NC")
            mods_bitmask &= ~64  # Remove DT bit
        if mods_bitmask & 8192:  # AP (Autopilot)
            mods.append("AP")
            mods_bitmask &= ~128  # Remove RX bit
        if mods_bitmask & 16384:  # PF (Perfect)
            mods.append("PF")
            mods_bitmask &= ~32  # Remove SD bit

        # Add remaining mods
        for bit, mod_name in mod_mapping.items():
            if mods_bitmask & bit:
                mods.append(mod_name)

        return mods

    def calculate_duration(self, frames: List[Dict[str, Any]]) -> float:
        """Calculate replay duration in seconds"""
        if not frames:
            return 0.0

        last_frame_time = frames[-1]["time"]  # in milliseconds
        return last_frame_time / 1000.0

    def read_byte(self, f) -> int:
        """Read a single byte"""
        return struct.unpack("<b", f.read(1))[0]

    def read_short(self, f) -> int:
        """Read a short (2 bytes)"""
        return struct.unpack("<h", f.read(2))[0]

    def read_int(self, f) -> int:
        """Read an int (4 bytes)"""
        return struct.unpack("<i", f.read(4))[0]

    def read_long(self, f) -> int:
        """Read a long (8 bytes)"""
        return struct.unpack("<q", f.read(8))[0]

    def read_string(self, f) -> str:
        """Read a string (byte + string)"""
        if self.read_byte(f) == 0x0B:
            length = self.read_uleb128(f)
            return f.read(length).decode("utf-8")
        return ""

    def read_uleb128(self, f) -> int:
        """Read ULEB128 variable-length integer"""
        result = 0
        shift = 0

        while True:
            byte = f.read(1)
            if not byte:
                break
            byte_val = ord(byte)
            result |= (byte_val & 0x7F) << shift
            if not (byte_val & 0x80):
                break
            shift += 7

        return result

    def get_replay_summary(self, replay_data: Dict[str, Any]) -> Dict[str, Any]:
        """Get a summary of the replay data"""
        if not replay_data:
            return {}

        frames = replay_data.get("frames", [])
        key_presses = sum(1 for frame in frames if frame["keys"] > 0)

        return {
            "player": replay_data.get("player_name", "Unknown"),
            "score": replay_data.get("score_info", {}).get("total_score", 0),
            "accuracy": self.calculate_accuracy(replay_data),
            "max_combo": replay_data.get("score_info", {}).get("max_combo", 0),
            "mods": replay_data.get("mods", []),
            "key_count": replay_data.get("key_count", 4),
            "duration": replay_data.get("duration", 0),
            "key_presses": key_presses,
            "frame_count": len(frames),
        }

    def calculate_accuracy(self, replay_data: Dict[str, Any]) -> float:
        """Calculate accuracy from replay data"""
        score_info = replay_data.get("score_info", {})

        count_300 = score_info.get("count_300", 0)
        count_100 = score_info.get("count_100", 0)
        count_50 = score_info.get("count_50", 0)
        count_miss = score_info.get("count_miss", 0)

        total_objects = count_300 + count_100 + count_50 + count_miss

        if total_objects == 0:
            return 0.0

        accuracy = (count_300 * 300 + count_100 * 100 + count_50 * 50) / (
            total_objects * 300
        )
        return accuracy * 100

    def get_active_keys_at_time(
        self, replay_data: Dict[str, Any], target_time_ms: float
    ) -> Dict[str, bool]:
        """Get which keys are active at a specific time"""
        if not replay_data or "frames" not in replay_data:
            return {}

        frames = replay_data["frames"]
        if not frames:
            return {}

        # Find the frame closest to the target time
        closest_frame = min(
            frames, key=lambda frame: abs(frame["time"] - target_time_ms)
        )
        return closest_frame.get("key_state", {})
