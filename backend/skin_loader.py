import os
import configparser
from PIL import Image
import cv2
import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from pathlib import Path


class SkinLoader:
    def __init__(self, config):
        self.config = config
        self.skin_cache = {}

    def load_skin(self, skin_name: str, key_count: int) -> Dict[str, Any]:
        """Load a complete osu! skin with layout information"""
        if skin_name in self.skin_cache:
            return self.skin_cache[skin_name]

        skin_path = Path(self.config.get_osu_directory()) / "Skins" / skin_name
        if not skin_path.exists():
            return self.load_default_skin(key_count)

        print(f"Loading skin: {skin_name} from {skin_path}")

        skin_data = {
            "name": skin_name,
            "path": str(skin_path),
            "mania": self.load_mania_elements(skin_path, key_count),
            "config": self.parse_skin_ini(skin_path),
            "layout": self.calculate_skin_layout(skin_path, key_count),
        }

        self.skin_cache[skin_name] = skin_data
        return skin_data

    def calculate_skin_layout(self, skin_path: Path, key_count: int) -> Dict[str, Any]:
        """Calculate playfield layout based on skin configuration"""
        config = self.parse_skin_ini(skin_path)
        mania_config = config.get("Mania", {})

        # Get column widths from skin.ini or use defaults
        column_widths = self.parse_column_widths(
            mania_config.get("ColumnWidth", ""), key_count
        )
        column_spacing = self.parse_column_spacing(
            mania_config.get("ColumnLine", ""), key_count
        )

        # Calculate total playfield width
        total_width = sum(column_widths) + sum(column_spacing)

        # Get judgement line position (where notes are hit)
        judgement_line = int(mania_config.get("JudgementLine", "400"))

        # Get stage positioning
        stage_left = int(mania_config.get("StageLeft", "0"))
        stage_right = int(mania_config.get("StageRight", "0"))

        return {
            "column_widths": column_widths,
            "column_spacing": column_spacing,
            "total_width": total_width,
            "judgement_line": judgement_line,
            "stage_left": stage_left,
            "stage_right": stage_right,
            "key_count": key_count,
        }

    def parse_column_widths(self, column_width_str: str, key_count: int) -> List[int]:
        """Parse column widths from skin.ini"""
        if column_width_str:
            try:
                widths = [int(w.strip()) for w in column_width_str.split(",")]
                if len(widths) >= key_count:
                    return widths[:key_count]
                elif len(widths) == 1:
                    return [widths[0]] * key_count
            except (ValueError, IndexError):
                pass

        # Default widths based on key count
        default_widths = {
            4: [80, 80, 80, 80],
            5: [70, 70, 70, 70, 70],
            6: [60, 60, 60, 60, 60, 60],
            7: [55, 55, 55, 55, 55, 55, 55],
            8: [50, 50, 50, 50, 50, 50, 50, 50],
            9: [45, 45, 45, 45, 45, 45, 45, 45, 45],
        }
        return default_widths.get(key_count, [64] * key_count)

    def parse_column_spacing(self, column_line_str: str, key_count: int) -> List[int]:
        """Parse column spacing from skin.ini"""
        if column_line_str:
            try:
                spacing = [int(s.strip()) for s in column_line_str.split(",")]
                if len(spacing) >= key_count - 1:
                    return spacing[: key_count - 1]
            except (ValueError, IndexError):
                pass

        # Default spacing
        return [2] * (key_count - 1)

    def load_mania_elements(self, skin_path: Path, key_count: int) -> Dict[str, Any]:
        """Load mania-specific skin elements"""
        return {
            "notes": self.load_mania_notes(skin_path, key_count),
            "stage": self.load_stage_elements(skin_path, key_count),
            "judgements": self.load_judgement_elements(skin_path),
            "hit_lighting": self.load_hit_lighting(skin_path),
        }

    def load_mania_notes(
        self, skin_path: Path, key_count: int
    ) -> Dict[str, np.ndarray]:
        """Load mania note images"""
        notes = {}

        # Note types and their naming patterns
        note_types = [
            ("note", ["L", "R", ""]),
            ("holdhead", ["L", "R", ""]),
            ("holdbody", ["L", "R", ""]),
            ("holdtail", ["L", "R", ""]),
        ]

        for note_type, variants in note_types:
            for variant in variants:
                for lane in range(key_count):
                    # Try different filename patterns
                    patterns = [
                        f"mania-{note_type}{variant}{lane}",
                        f"mania-{note_type}{variant}-{lane}",
                        f"mania-{note_type}{lane}",
                        f"mania-{note_type}-{lane}",
                        f"mania-{note_type}{variant}",
                        f"mania-{note_type}",
                        f"{note_type}{variant}{lane}",
                        f"{note_type}",
                    ]

                    for pattern in patterns:
                        img = self.load_skin_image(skin_path, pattern)
                        if img is not None:
                            key = f"{note_type}{variant}_{lane}".rstrip("_")
                            notes[key] = img
                            break

        return notes

    def load_stage_elements(self, skin_path: Path, key_count: int) -> Dict[str, Any]:
        """Load stage background and elements"""
        stage = {}

        # Stage background
        stage_bg = self.load_skin_image(skin_path, "mania-stage-background")
        if stage_bg is not None:
            stage["background"] = stage_bg

        # Lane backgrounds
        stage["lanes"] = {}
        for i in range(key_count):
            lane_img = self.load_skin_image(skin_path, f"mania-lane-{i}")
            if lane_img is not None:
                stage["lanes"][f"lane_{i}"] = lane_img

        # Stage borders
        stage["left_border"] = self.load_skin_image(skin_path, "mania-stage-left")
        stage["right_border"] = self.load_skin_image(skin_path, "mania-stage-right")

        return stage

    def load_judgement_elements(self, skin_path: Path) -> Dict[str, np.ndarray]:
        """Load judgement text images"""
        judgements = {}
        judgement_types = ["hit300", "hit100", "hit50", "hit0", "hit300g", "hit300k"]

        for j_type in judgement_types:
            img = self.load_skin_image(skin_path, j_type)
            if img is not None:
                judgements[j_type] = img

        return judgements

    def load_hit_lighting(self, skin_path: Path) -> Dict[str, np.ndarray]:
        """Load hit lighting effects"""
        lighting = {}
        for i in range(1, 10):
            img = self.load_skin_image(skin_path, f"lightingN-{i}")
            if img is not None:
                lighting[f"lighting_{i}"] = img

        return lighting

    def load_skin_image(self, skin_path: Path, filename: str) -> Optional[np.ndarray]:
        """Load a skin image with support for multiple formats"""
        extensions = [".png", ".jpg", ".jpeg"]

        for ext in extensions:
            # Try @2x high resolution first
            hr_path = skin_path / f"{filename}@2x{ext}"
            if hr_path.exists():
                return self.load_image_file(hr_path)

            # Try normal resolution
            normal_path = skin_path / f"{filename}{ext}"
            if normal_path.exists():
                return self.load_image_file(normal_path)

        return None

    def load_image_file(self, image_path: Path) -> Optional[np.ndarray]:
        """Load image file with proper color handling"""
        try:
            pil_img = Image.open(image_path)
            if pil_img.mode != "RGBA":
                pil_img = pil_img.convert("RGBA")

            img_array = np.array(pil_img)

            # Convert RGBA to BGRA for OpenCV
            if len(img_array.shape) == 3 and img_array.shape[2] == 4:
                img_array = cv2.cvtColor(img_array, cv2.COLOR_RGBA2BGRA)
            elif len(img_array.shape) == 3 and img_array.shape[2] == 3:
                img_array = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)

            return img_array

        except Exception as e:
            print(f"Error loading image {image_path}: {e}")
            return None

    def parse_skin_ini(self, skin_path: Path) -> Dict[str, Any]:
        """Parse skin.ini configuration file"""
        config = {}
        ini_path = skin_path / "skin.ini"

        if not ini_path.exists():
            return config

        try:
            parser = configparser.ConfigParser()
            parser.optionxform = lambda option: option  # Preserve case

            with open(ini_path, "r", encoding="utf-8") as f:
                content = f.read()
                parser.read_string(content)

            for section in parser.sections():
                config[section] = dict(parser.items(section))

        except Exception as e:
            print(f"Error parsing skin.ini: {e}")

        return config

    def load_default_skin(self, key_count: int) -> Dict[str, Any]:
        """Create a default skin when no skin is available"""
        return {
            "name": "default",
            "path": "",
            "mania": {
                "notes": {},
                "stage": {},
                "judgements": {},
                "hit_lighting": {},
            },
            "config": {},
            "layout": self.calculate_default_layout(key_count),
        }

    def calculate_default_layout(self, key_count: int) -> Dict[str, Any]:
        """Calculate default layout"""
        column_widths = [64] * key_count
        column_spacing = [2] * (key_count - 1)
        total_width = sum(column_widths) + sum(column_spacing)

        return {
            "column_widths": column_widths,
            "column_spacing": column_spacing,
            "total_width": total_width,
            "judgement_line": 400,
            "stage_left": 0,
            "stage_right": 0,
            "key_count": key_count,
        }

    def get_available_skins(self) -> List[str]:
        """Get list of available skins"""
        try:
            osu_path = self.config.get_osu_directory()
            if not osu_path:
                return []

            skins_path = Path(osu_path) / "Skins"
            if not skins_path.exists():
                return []

            skins = []
            for item in skins_path.iterdir():
                if item.is_dir() and self.is_valid_skin(item):
                    skins.append(item.name)

            return sorted(skins)
        except Exception as e:
            print(f"Error getting available skins: {e}")
            return []

    def is_valid_skin(self, skin_path: Path) -> bool:
        """Check if directory contains valid skin elements"""
        # Check for common skin files
        common_files = ["skin.ini", "approachcircle.png", "hitcircle.png"]
        for file in common_files:
            if (skin_path / file).exists():
                return True

        # Check for any image files
        for ext in ["*.png", "*.jpg", "*.jpeg"]:
            if list(skin_path.glob(ext)):
                return True

        return False
