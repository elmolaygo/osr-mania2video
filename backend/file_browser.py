import os
import platform
from pathlib import Path
from typing import Dict, List, Optional
from fastapi import HTTPException


class FileBrowser:
    def __init__(self, config):
        self.config = config
        self.system = platform.system()

    def get_initial_paths(self) -> List[Dict]:
        """Get initial paths based on operating system"""
        paths = []

        if self.system == "Windows":
            # Windows drives
            for drive in self._get_windows_drives():
                paths.append(
                    {"name": drive, "path": drive, "type": "drive", "icon": "💾"}
                )

            # Common locations
            common_paths = [
                ("Desktop", "Desktop", "📁"),
                ("Documents", "Documents", "📁"),
                ("Downloads", "Downloads", "📁"),
                ("Music", "Music", "🎵"),
                ("Pictures", "Pictures", "🖼️"),
                ("Videos", "Videos", "🎬"),
            ]

            user_profile = os.path.expanduser("~")
            for name, folder, icon in common_paths:
                folder_path = Path(user_profile) / folder
                if folder_path.exists():
                    paths.append(
                        {
                            "name": name,
                            "path": str(folder_path),
                            "type": "directory",
                            "icon": icon,
                        }
                    )

        elif self.system == "Darwin":  # macOS
            paths.extend(
                [
                    {
                        "name": "Home",
                        "path": str(Path.home()),
                        "type": "directory",
                        "icon": "🏠",
                    },
                    {
                        "name": "Desktop",
                        "path": str(Path.home() / "Desktop"),
                        "type": "directory",
                        "icon": "📁",
                    },
                    {
                        "name": "Documents",
                        "path": str(Path.home() / "Documents"),
                        "type": "directory",
                        "icon": "📁",
                    },
                    {
                        "name": "Downloads",
                        "path": str(Path.home() / "Downloads"),
                        "type": "directory",
                        "icon": "📁",
                    },
                ]
            )

        else:  # Linux/Unix
            paths.extend(
                [
                    {
                        "name": "Home",
                        "path": str(Path.home()),
                        "type": "directory",
                        "icon": "🏠",
                    },
                    {
                        "name": "Desktop",
                        "path": str(Path.home() / "Desktop"),
                        "type": "directory",
                        "icon": "📁",
                    },
                    {
                        "name": "Documents",
                        "path": str(Path.home() / "Documents"),
                        "type": "directory",
                        "icon": "📁",
                    },
                ]
            )

        # Add osu! directory if set
        osu_path = self.config.get_osu_directory()
        if osu_path and Path(osu_path).exists():
            paths.append(
                {
                    "name": "osu! Directory",
                    "path": osu_path,
                    "type": "directory",
                    "icon": "🎮",
                }
            )

        return paths

    def _get_windows_drives(self) -> List[str]:
        """Get all available drives on Windows"""
        try:
            import string

            drives = []
            for letter in string.ascii_uppercase:
                drive_path = f"{letter}:\\"
                if os.path.exists(drive_path):
                    drives.append(drive_path)
            return drives
        except ImportError:
            return ["C:\\"]

    def browse_directory(self, path: str) -> Dict:
        """Browse a directory and return its contents"""
        try:
            path_obj = Path(path)

            if not path_obj.exists():
                raise HTTPException(status_code=404, detail="Path does not exist")

            if not path_obj.is_dir():
                raise HTTPException(status_code=400, detail="Path is not a directory")

            # Get parent directory if not root
            parent_path = None
            if path_obj.parent != path_obj:
                parent_path = str(path_obj.parent)

            items = []

            # List directory contents
            for item in path_obj.iterdir():
                try:
                    if item.is_dir():
                        items.append(
                            {
                                "name": item.name,
                                "path": str(item),
                                "type": "directory",
                                "icon": "📁",
                                "size": None,
                                "modified": item.stat().st_mtime,
                            }
                        )
                    elif item.suffix.lower() in [
                        ".osr",
                        ".mp4",
                        ".avi",
                        ".mov",
                        ".webm",
                        ".gif",
                    ]:
                        icon = self._get_file_icon(item.suffix.lower())
                        stat = item.stat()
                        items.append(
                            {
                                "name": item.name,
                                "path": str(item),
                                "type": "file",
                                "icon": icon,
                                "size": stat.st_size,
                                "modified": stat.st_mtime,
                                "extension": item.suffix.lower(),
                            }
                        )
                except (PermissionError, OSError):
                    # Skip items we can't access
                    continue

            # Sort: directories first, then files, both alphabetically
            items.sort(key=lambda x: (x["type"] != "directory", x["name"].lower()))

            return {
                "current_path": str(path_obj),
                "parent_path": parent_path,
                "items": items,
                "is_root": self._is_root_path(str(path_obj)),
            }

        except PermissionError:
            raise HTTPException(status_code=403, detail="Permission denied")
        except Exception as e:
            raise HTTPException(
                status_code=500, detail=f"Error browsing directory: {str(e)}"
            )

    def _get_file_icon(self, extension: str) -> str:
        """Get appropriate icon for file type"""
        icon_map = {
            ".osr": "🎮",
            ".mp4": "🎥",
            ".avi": "🎥",
            ".mov": "🎥",
            ".webm": "🎥",
            ".gif": "🖼️",
            ".png": "🖼️",
            ".jpg": "🖼️",
            ".jpeg": "🖼️",
        }
        return icon_map.get(extension, "📄")

    def _is_root_path(self, path: str) -> bool:
        """Check if path is a root directory"""
        path_obj = Path(path)
        if self.system == "Windows":
            return len(path_obj.parts) == 1 and path.endswith("\\")
        else:
            return path_obj == path_obj.parent

    def search_files(self, path: str, pattern: str) -> List[Dict]:
        """Search for files matching pattern"""
        try:
            path_obj = Path(path)
            if not path_obj.exists() or not path_obj.is_dir():
                return []

            matches = []
            for item in path_obj.rglob(pattern):
                if item.is_file() and item.suffix.lower() in [".osr"]:
                    stat = item.stat()
                    matches.append(
                        {
                            "name": item.name,
                            "path": str(item),
                            "type": "file",
                            "icon": "🎮",
                            "size": stat.st_size,
                            "modified": stat.st_mtime,
                            "parent": str(item.parent),
                        }
                    )

            return matches[:100]  # Limit results

        except (PermissionError, OSError):
            return []

    def get_file_info(self, file_path: str) -> Optional[Dict]:
        """Get detailed information about a file"""
        try:
            path_obj = Path(file_path)
            if not path_obj.exists() or not path_obj.is_file():
                return None

            stat = path_obj.stat()
            return {
                "name": path_obj.name,
                "path": str(path_obj),
                "size": stat.st_size,
                "modified": stat.st_mtime,
                "created": stat.st_ctime,
                "extension": path_obj.suffix.lower(),
                "type": "file",
            }

        except (PermissionError, OSError):
            return None
