"""Constants dan enumerations"""
from enum import Enum

# HTTP Headers
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

# Download
DEFAULT_CHUNK_SIZE = 8192  # 8 KB per read
DEFAULT_TIMEOUT = 30  # seconds
MAX_RETRIES = 3
RETRY_DELAY = 2  # seconds

# Segmented download
MIN_SEGMENT_SIZE = 1024 * 1024  # 1 MB minimum
DEFAULT_SEGMENT_COUNT = 4
MAX_SEGMENT_COUNT = 16

# Storage
DEFAULT_DOWNLOAD_DIR = "Downloads"
TEMP_FILE_SUFFIX = ".tmp"
METADATA_FILE_SUFFIX = ".meta"


class DownloadStatus(Enum):
    """Download status enumeration"""
    PENDING = "pending"
    DOWNLOADING = "downloading"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SegmentStatus(Enum):
    """Segment status enumeration"""
    PENDING = "pending"
    DOWNLOADING = "downloading"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
