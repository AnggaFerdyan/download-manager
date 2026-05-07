"""Multi-thread segmented downloader untuk kecepatan maksimal.

KONSEP MULTI-THREAD DOWNLOAD:
============================

Problem STEP 1-2:
  Download single-thread terbatas oleh:
  - Kecepatan server single connection
  - Latency jika connection bandwidth tidak fully utilized
  - Tidak optimal untuk file sangat besar

Solusi STEP 3: Multi-thread Segments
  
  Normal single-thread:
  ┌─────────────────────────────────┐
  │ Connection 1: Download 0-100MB  │  → Total time: 10s
  └─────────────────────────────────┘
  
  Multi-thread 4 segments:
  ┌────────────┐
  │ Seg 1: 0   │ ─┐
  │ -25MB      │  ├─ Total time: 2.5s (4x faster!)
  └────────────┘  │
  ┌────────────┐  │
  │ Seg 2: 25  │ ─┤ Parallel
  │ -50MB      │  │ downloads
  └────────────┘  │
  ┌────────────┐  │
  │ Seg 3: 50  │ ─┤
  │ -75MB      │  │
  └────────────┘  │
  ┌────────────┐  │
  │ Seg 4: 75  │ ─┘
  │ -100MB     │
  └────────────┘

  Requirements:
  1. Server harus support HTTP Range (206 Partial Content)
  2. File size harus diketahui (Content-Length)
  3. Segment size minimal ~1MB (MIN_SEGMENT_SIZE)

Technical Details:
  - Setiap segment download di thread terpisah
  - Setiap thread baca chunk dan simpan ke file
  - File pointer berbeda per thread (no conflict)
  - Setelah semua selesai: file sudah complete, no reassembly needed!

Reassembly Strategy:
  Method 1: Write offset (what we use)
    - Open file single, 4 thread write ke offset berbeda
    - Thread 1 write offset 0-25MB
    - Thread 2 write offset 25-50MB
    - Thread 3 write offset 50-75MB
    - Thread 4 write offset 75-100MB
    - Result: File langsung jadi complete ✅

  Method 2: Merge segments (alternative)
    - Setiap thread output ke segment file terpisah
    - Setelah selesai: merge segment1+segment2+segment3+segment4
    - More complex, require reassembly step
"""

import os
import json
import time
import threading
from typing import Optional, Callable, List
from dataclasses import dataclass, asdict, field
from enum import Enum
import traceback

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .constants import (
    DEFAULT_USER_AGENT,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_TIMEOUT,
    MIN_SEGMENT_SIZE,
    DEFAULT_SEGMENT_COUNT,
    MAX_SEGMENT_COUNT,
    TEMP_FILE_SUFFIX,
    METADATA_FILE_SUFFIX,
    DownloadStatus,
    SegmentStatus,
)
from .downloader import DownloadProgress
from ..utils.logger import setup_logger
from ..utils.formatters import format_bytes, format_speed, format_time, calculate_eta
from ..utils.validators import validate_url, validate_directory, get_safe_filename


logger = setup_logger(__name__)


@dataclass
class Segment:
    """Segment untuk multi-thread download.
    
    Attributes:
        id: Segment ID (0, 1, 2, ...)
        start: Start byte position
        end: End byte position (inclusive)
        downloaded: Bytes downloaded untuk segment ini
        status: Current status (PENDING, DOWNLOADING, COMPLETED, FAILED)
        error: Error message jika failed
    """
    id: int
    start: int
    end: int
    downloaded: int = 0
    status: str = SegmentStatus.PENDING.value
    error: Optional[str] = None
    
    @property
    def size(self) -> int:
        """Total bytes untuk segment ini."""
        return self.end - self.start + 1
    
    @property
    def remaining(self) -> int:
        """Bytes belum didownload."""
        return self.size - self.downloaded
    
    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: dict) -> "Segment":
        """Create dari dictionary."""
        return cls(**data)


@dataclass
class SegmentedDownloadMetadata:
    """Metadata untuk segmented download persistence."""
    url: str
    filename: str
    output_file: str
    total_size: int
    segment_count: int
    segments: List[dict] = field(default_factory=list)  # List of Segment.to_dict()
    supports_range: bool = True
    status: str = DownloadStatus.DOWNLOADING.value
    start_time: float = 0.0
    paused_time: Optional[float] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return asdict(self)
    
    def to_json(self) -> str:
        """Convert to JSON."""
        return json.dumps(self.to_dict(), indent=2)
    
    @classmethod
    def from_json(cls, json_str: str) -> "SegmentedDownloadMetadata":
        """Create dari JSON."""
        data = json.loads(json_str)
        return cls(**data)


class SegmentedDownloader:
    """Multi-thread segmented downloader untuk kecepatan maksimal.
    
    Features:
    - Parallel segment download dengan multiple threads
    - Automatic segment calculation
    - Metadata persistence untuk resume
    - Progress tracking per segment
    - HTTP Range request support
    - Fallback ke single-thread jika server tidak support Range
    
    Optimal untuk:
    - File besar (>10 MB)
    - Kecepatan tinggi
    - Reliable network
    
    Usage:
        downloader = SegmentedDownloader(segment_count=4)
        progress = downloader.download(
            url="https://example.com/large_file.zip",
            output_path="Downloads",
            progress_callback=on_progress
        )
    """
    
    def __init__(
        self,
        segment_count: int = DEFAULT_SEGMENT_COUNT,
        timeout: int = DEFAULT_TIMEOUT,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ):
        """Initialize segmented downloader.
        
        Args:
            segment_count: Number of segments (threads) - default 4
            timeout: Request timeout in seconds
            chunk_size: Size per read in bytes
        """
        if not (1 <= segment_count <= MAX_SEGMENT_COUNT):
            segment_count = DEFAULT_SEGMENT_COUNT
        
        self.segment_count = segment_count
        self.timeout = timeout
        self.chunk_size = chunk_size
        self.session = self._create_session()
        
        # State
        self.metadata: Optional[SegmentedDownloadMetadata] = None
        self.segments: List[Segment] = []
        self.status = DownloadStatus.PENDING
        self.is_paused = False
        self.progress = DownloadProgress()
        self._lock = threading.Lock()
        
        logger.info(f"SegmentedDownloader initialized (segments: {segment_count})")
    
    def _create_session(self) -> requests.Session:
        """Create session dengan retry."""
        session = requests.Session()
        retry = Retry(
            total=3,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "HEAD"],
            backoff_factor=0.1,
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.headers.update({"User-Agent": DEFAULT_USER_AGENT})
        return session
    
    def _check_range_support(self, url: str) -> bool:
        """Check apakah server support HTTP Range."""
        try:
            response = self.session.head(url, timeout=self.timeout, allow_redirects=True)
            response.raise_for_status()
            accept_ranges = response.headers.get("accept-ranges", "").lower()
            supports = accept_ranges == "bytes"
            logger.info(f"Range support: {supports}")
            return supports
        except Exception as e:
            logger.warning(f"Could not check range support: {e}")
            return False
    
    def _get_remote_file_info(self, url: str) -> tuple[int, Optional[str]]:
        """Get remote file size dan filename."""
        try:
            response = self.session.head(url, timeout=self.timeout, allow_redirects=True)
            response.raise_for_status()
            
            file_size = -1
            if "content-length" in response.headers:
                file_size = int(response.headers["content-length"])
            
            filename = None
            if "content-disposition" in response.headers:
                disposition = response.headers["content-disposition"]
                if "filename=" in disposition:
                    filename = disposition.split("filename=")[-1].strip('"\'')
            
            return file_size, filename
        except Exception as e:
            logger.error(f"Error getting file info: {e}")
            return -1, None
    
    def _calculate_segments(self, total_size: int) -> List[Segment]:
        """Calculate segment boundaries.
        
        Args:
            total_size: Total file size
            
        Returns:
            List of Segment objects
        """
        segments = []
        
        # Jika file terlalu kecil, gunakan single segment
        if total_size < MIN_SEGMENT_SIZE * 2:
            logger.info(f"File too small ({format_bytes(total_size)}), using single segment")
            segments.append(Segment(
                id=0,
                start=0,
                end=total_size - 1,
            ))
            return segments
        
        # Calculate segment size
        segment_size = total_size // self.segment_count
        
        # Create segments
        for i in range(self.segment_count):
            start = i * segment_size
            
            # Last segment take remaining bytes
            if i == self.segment_count - 1:
                end = total_size - 1
            else:
                end = start + segment_size - 1
            
            segment = Segment(
                id=i,
                start=start,
                end=end,
            )
            segments.append(segment)
            logger.info(f"Segment {i}: {format_bytes(start)}-{format_bytes(end)} ({format_bytes(segment.size)})")
        
        return segments
    
    def _save_metadata(self, metadata_file: str):
        """Save metadata ke JSON file."""
        try:
            self.metadata.segments = [s.to_dict() for s in self.segments]
            with open(metadata_file, "w") as f:
                f.write(self.metadata.to_json())
            logger.info(f"Metadata saved: {metadata_file}")
        except Exception as e:
            logger.error(f"Error saving metadata: {e}")
    
    def _download_segment(
        self,
        url: str,
        output_file: str,
        segment: Segment,
        progress_callback: Optional[Callable] = None,
    ):
        """Download single segment dalam thread.
        
        Args:
            url: URL to download
            output_file: Output file path
            segment: Segment object
            progress_callback: Progress callback
        """
        try:
            logger.info(f"Starting segment {segment.id} ({format_bytes(segment.start)}-{format_bytes(segment.end)})")
            
            # Setup Range header
            headers = {
                "Range": f"bytes={segment.start + segment.downloaded}-{segment.end}"
            }
            
            # Download segment
            response = self.session.get(
                url,
                headers=headers,
                timeout=self.timeout,
                stream=True,
                allow_redirects=True
            )
            
            if response.status_code not in [200, 206]:
                raise Exception(f"HTTP {response.status_code}")
            
            # Write segment ke file dengan offset
            with open(output_file, "r+b") as f:
                f.seek(segment.start + segment.downloaded)
                
                for chunk in response.iter_content(chunk_size=self.chunk_size):
                    if chunk:
                        # Check pause flag
                        while self.is_paused:
                            time.sleep(0.1)
                        
                        f.write(chunk)
                        
                        with self._lock:
                            segment.downloaded += len(chunk)
                            self.progress.downloaded += len(chunk)
                            
                            # Update speed & ETA
                            elapsed = time.time() - self.progress.start_time
                            if elapsed > 0:
                                self.progress.speed = self.progress.downloaded / elapsed
                                self.progress.eta = calculate_eta(
                                    self.progress.downloaded,
                                    self.progress.total,
                                    self.progress.speed
                                )
            
            # Segment selesai
            with self._lock:
                segment.status = SegmentStatus.COMPLETED.value
            logger.info(f"Segment {segment.id} completed")
            
        except Exception as e:
            with self._lock:
                segment.status = SegmentStatus.FAILED.value
                segment.error = str(e)
            logger.error(f"Segment {segment.id} failed: {e}")
    
    def download(
        self,
        url: str,
        output_path: str = "Downloads",
        filename: Optional[str] = None,
        progress_callback: Optional[Callable[[DownloadProgress], None]] = None,
    ) -> DownloadProgress:
        """Start segmented download.
        
        Args:
            url: URL to download
            output_path: Output directory
            filename: Custom filename
            progress_callback: Progress callback
            
        Returns:
            DownloadProgress object
        """
        self.progress = DownloadProgress()
        
        # Validate
        if not validate_url(url):
            self.progress.error = f"Invalid URL: {url}"
            self.status = DownloadStatus.FAILED
            return self.progress
        
        if not validate_directory(output_path):
            self.progress.error = f"Invalid output directory: {output_path}"
            self.status = DownloadStatus.FAILED
            return self.progress
        
        logger.info(f"Starting segmented download: {url}")
        
        # Get file info
        file_size, remote_filename = self._get_remote_file_info(url)
        
        if file_size <= 0:
            self.progress.error = "Could not determine file size"
            self.status = DownloadStatus.FAILED
            return self.progress
        
        # Determine filename
        if not filename:
            filename = remote_filename or url.split("/")[-1] or "download"
        filename = get_safe_filename(filename)
        
        # Setup paths
        output_file = os.path.join(output_path, filename)
        temp_file = output_file + TEMP_FILE_SUFFIX
        metadata_file = output_file + METADATA_FILE_SUFFIX
        
        # Check range support
        supports_range = self._check_range_support(url)
        
        # Calculate segments
        self.segments = self._calculate_segments(file_size)
        
        # Create metadata
        self.metadata = SegmentedDownloadMetadata(
            url=url,
            filename=filename,
            output_file=output_file,
            total_size=file_size,
            segment_count=len(self.segments),
            supports_range=supports_range,
            start_time=time.time(),
        )
        
        # Setup progress
        self.progress.total = file_size
        self.progress.status = DownloadStatus.DOWNLOADING
        self.progress.start_time = time.time()
        self.status = DownloadStatus.DOWNLOADING
        
        # Create temp file dengan pre-allocated space
        try:
            with open(temp_file, "wb") as f:
                f.seek(file_size - 1)
                f.write(b"\0")
            logger.info(f"Temp file created: {temp_file}")
        except Exception as e:
            self.progress.error = f"Error creating temp file: {e}"
            self.status = DownloadStatus.FAILED
            return self.progress
        
        # Start threads
        threads = []
        for segment in self.segments:
            if not supports_range and segment.id > 0:
                # Fallback: hanya download segment 0 jika tidak support range
                logger.warning("Server doesn't support ranges, downloading single segment only")
                break
            
            thread = threading.Thread(
                target=self._download_segment,
                args=(url, temp_file, segment, progress_callback),
                name=f"Segment-{segment.id}",
                daemon=False
            )
            thread.start()
            threads.append(thread)
        
        # Wait untuk semua threads selesai
        last_callback_time = time.time()
        while any(t.is_alive() for t in threads):
            time.sleep(0.1)
            
            # Callback progress
            current_time = time.time()
            if progress_callback and (current_time - last_callback_time) >= 0.5:
                progress_callback(self.progress)
                last_callback_time = current_time
        
        # Check jika ada segment yang failed
        failed_segments = [s for s in self.segments if s.status == SegmentStatus.FAILED.value]
        if failed_segments:
            self.progress.status = DownloadStatus.FAILED
            self.progress.error = f"{len(failed_segments)} segment(s) failed"
            self.status = DownloadStatus.FAILED
            logger.error(self.progress.error)
            return self.progress
        
        # All segments complete - rename temp file
        try:
            if os.path.exists(output_file):
                os.remove(output_file)
            os.rename(temp_file, output_file)
        except Exception as e:
            self.progress.error = f"Error finalizing file: {e}"
            self.status = DownloadStatus.FAILED
            logger.error(self.progress.error)
            return self.progress
        
        # Download complete
        self.progress.status = DownloadStatus.COMPLETED
        self.progress.elapsed_time = time.time() - self.progress.start_time
        self.status = DownloadStatus.COMPLETED
        self.metadata.status = DownloadStatus.COMPLETED.value
        
        # Save final metadata
        self._save_metadata(metadata_file)
        
        # Final callback
        if progress_callback:
            progress_callback(self.progress)
        
        logger.info(f"Download completed: {output_file}")
        logger.info(f"Total time: {format_time(self.progress.elapsed_time)}")
        logger.info(f"Average speed: {format_speed(self.progress.downloaded / self.progress.elapsed_time)}")
        
        return self.progress
    
    def close(self):
        """Close session."""
        if self.session:
            self.session.close()
    
    def __enter__(self):
        """Context manager."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager cleanup."""
        self.close()
