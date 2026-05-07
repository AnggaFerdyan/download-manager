"""Formatting utilities untuk display"""
import time
from typing import Tuple


def format_bytes(bytes_val: int) -> str:
    """Convert bytes to human readable format.
    
    Args:
        bytes_val: Bytes value
        
    Returns:
        Formatted string (e.g., "1.5 MB", "2.3 GB")
    """
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if bytes_val < 1024.0:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024.0
    return f"{bytes_val:.2f} PB"


def format_speed(bytes_per_second: float) -> str:
    """Convert bytes per second to human readable speed.
    
    Args:
        bytes_per_second: Speed in bytes per second
        
    Returns:
        Formatted speed string (e.g., "1.5 MB/s", "2.3 KB/s")
    """
    return f"{format_bytes(int(bytes_per_second))}/s"


def format_time(seconds: float) -> str:
    """Convert seconds to human readable time.
    
    Args:
        seconds: Time in seconds
        
    Returns:
        Formatted time string (e.g., "1h 30m 45s", "2m 30s")
    """
    if seconds < 0:
        return "Unknown"
    
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    
    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    elif minutes > 0:
        return f"{minutes}m {secs}s"
    else:
        return f"{secs}s"


def calculate_eta(downloaded: int, total: int, speed: float) -> float:
    """Calculate Estimated Time of Arrival.
    
    Args:
        downloaded: Bytes downloaded
        total: Total bytes
        speed: Download speed in bytes per second
        
    Returns:
        ETA in seconds
    """
    if speed <= 0 or downloaded >= total:
        return 0
    
    remaining = total - downloaded
    eta_seconds = remaining / speed
    return eta_seconds


def get_progress_bar(downloaded: int, total: int, width: int = 40) -> str:
    """Generate ASCII progress bar.
    
    Args:
        downloaded: Bytes downloaded
        total: Total bytes
        width: Progress bar width in characters
        
    Returns:
        ASCII progress bar string
    """
    if total == 0:
        percent = 0
    else:
        percent = (downloaded / total) * 100
    
    filled = int(width * downloaded / total) if total > 0 else 0
    bar = "█" * filled + "░" * (width - filled)
    
    return f"[{bar}] {percent:.1f}%"
