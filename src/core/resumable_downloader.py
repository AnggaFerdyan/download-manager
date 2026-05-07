"""Resume-capable downloader dengan HTTP Range support.

HTTP RANGE REQUEST KONSEP:
=========================

Problem STEP 1:
  Jika download terputus di 500 KB (dari 1 MB), harus download dari awal.
  Pemborosan waktu dan bandwidth!

Solusi STEP 2:
  Gunakan HTTP Range header untuk lanjutkan download dari byte terakhir.
  
  GET /file.zip HTTP/1.1
  Range: bytes=512000-   # Mulai dari byte 512000 sampai akhir
  
  Server Response:
  HTTP/1.1 206 Partial Content
  Content-Range: bytes 512000-1048575/1048576
  Content-Length: 536576  # Sisa bytes yang didownload

  → Download lanjut tanpa perlu ulang dari awal!

Server Compatibility:
  - Banyak server support HTTP 206 Partial Content
  - Cek dengan HEAD request: apakah support Range?
  - Header "Accept-Ranges: bytes" berarti server support
  - Jika tidak support: fallback ke full re-download (STEP 1)
"""

import os
import json
import time
from typing import Optional, Callable
from dataclasses import dataclass, asdict

import requests

from .constants import (
    DEFAULT_USER_AGENT,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    TEMP_FILE_SUFFIX,
    METADATA_FILE_SUFFIX,
    DownloadStatus,
)
from .downloader import BasicDownloader, DownloadProgress
from ..utils.logger import setup_logger
from ..utils.formatters import format_bytes, format_speed, format_time, calculate_eta
from ..utils.validators import validate_url, validate_directory, get_safe_filename


logger = setup_logger(__name__)


@dataclass
class DownloadMetadata:
    """Metadata untuk persistent download state.
    
    Disimpan dalam .meta file agar bisa resume setelah program ditutup.
    """
    url: str
    filename: str
    output_file: str
    total_size: int  # Total file size
    downloaded_size: int  # Bytes yang sudah downloaded
    start_time: float  # Epoch time ketika download dimulai
    paused_time: Optional[float] = None  # Epoch time ketika di-pause
    status: str = DownloadStatus.PENDING.value
    supports_range: bool = True  # Apakah server support HTTP Range?
    
    def to_dict(self) -> dict:
        """Convert to dictionary untuk JSON serialization."""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: dict) -> "DownloadMetadata":
        """Create instance dari dictionary."""
        return cls(**data)
    
    def to_json(self) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict(), indent=2)
    
    @classmethod
    def from_json(cls, json_str: str) -> "DownloadMetadata":
        """Create instance dari JSON string."""
        data = json.loads(json_str)
        return cls.from_dict(data)


class ResumableDownloader:
    """Downloader dengan pause/resume capability menggunakan HTTP Range.
    
    Features:
    - Download dapat di-pause dan di-resume
    - Metadata persistence (bisa resume setelah program ditutup)
    - HTTP Range request support detection
    - Fallback ke full re-download jika server tidak support Range
    - Progress tracking dan ETA calculation
    
    Usage:
        downloader = ResumableDownloader()
        
        # Download baru
        progress = downloader.download(
            url="https://example.com/file.zip",
            output_path="Downloads"
        )
        
        # Pause jika diperlukan
        downloader.pause()
        
        # Resume nanti
        progress = downloader.resume()
        
        # Atau langsung download tanpa pause
        while downloader.status == DownloadStatus.DOWNLOADING:
            time.sleep(1)
    """
    
    def __init__(self, timeout: int = DEFAULT_TIMEOUT, chunk_size: int = DEFAULT_CHUNK_SIZE):
        """Initialize resumable downloader."""
        self.timeout = timeout
        self.chunk_size = chunk_size
        self.session = self._create_session()
        
        # State management
        self.metadata: Optional[DownloadMetadata] = None
        self.status = DownloadStatus.PENDING
        self.is_paused = False
        self.progress = DownloadProgress()
        
        logger.info(f"ResumableDownloader initialized")
    
    def _create_session(self) -> requests.Session:
        """Create requests session."""
        session = requests.Session()
        session.headers.update({"User-Agent": DEFAULT_USER_AGENT})
        return session
    
    def _check_range_support(self, url: str) -> bool:
        """Check apakah server support HTTP Range requests.
        
        Cara: Lakukan HEAD request dan cek Accept-Ranges header.
        
        Args:
            url: URL to check
            
        Returns:
            True jika support, False jika tidak atau error
        """
        try:
            response = self.session.head(url, timeout=self.timeout, allow_redirects=True)
            response.raise_for_status()
            
            accept_ranges = response.headers.get("accept-ranges", "").lower()
            supports = accept_ranges == "bytes"
            
            logger.info(f"Range support check: {supports} (header: {accept_ranges})")
            return supports
            
        except Exception as e:
            logger.warning(f"Could not check range support: {e}")
            # Assume false jika tidak bisa check
            return False
    
    def _get_remote_file_info(self, url: str) -> tuple[int, Optional[str]]:
        """Get remote file size dan filename."""
        try:
            response = self.session.head(url, timeout=self.timeout, allow_redirects=True)
            response.raise_for_status()
            
            file_size = -1
            if "content-length" in response.headers:
                try:
                    file_size = int(response.headers["content-length"])
                except ValueError:
                    pass
            
            filename = None
            if "content-disposition" in response.headers:
                disposition = response.headers["content-disposition"]
                if "filename=" in disposition:
                    filename = disposition.split("filename=")[-1].strip('"\'')
            
            return file_size, filename
            
        except Exception as e:
            logger.error(f"Error fetching file info: {e}")
            return -1, None
    
    def _save_metadata(self, metadata_file: str):
        """Save metadata ke .meta file untuk persistence."""
        try:
            with open(metadata_file, "w") as f:
                f.write(self.metadata.to_json())
            logger.info(f"Metadata saved: {metadata_file}")
        except Exception as e:
            logger.error(f"Error saving metadata: {e}")
    
    def _load_metadata(self, metadata_file: str) -> Optional[DownloadMetadata]:
        """Load metadata dari .meta file."""
        try:
            if os.path.exists(metadata_file):
                with open(metadata_file, "r") as f:
                    metadata = DownloadMetadata.from_json(f.read())
                logger.info(f"Metadata loaded: {metadata_file}")
                return metadata
        except Exception as e:
            logger.error(f"Error loading metadata: {e}")
        return None
    
    def download(
        self,
        url: str,
        output_path: str = "Downloads",
        filename: Optional[str] = None,
        progress_callback: Optional[Callable[[DownloadProgress], None]] = None,
    ) -> DownloadProgress:
        """Start new download dengan resume capability.
        
        Args:
            url: URL to download
            output_path: Output directory
            filename: Custom filename
            progress_callback: Progress callback function
            
        Returns:
            DownloadProgress object
        """
        self.progress = DownloadProgress()
        
        # Validate input
        if not validate_url(url):
            self.progress.error = f"Invalid URL: {url}"
            self.status = DownloadStatus.FAILED
            logger.error(self.progress.error)
            return self.progress
        
        if not validate_directory(output_path):
            self.progress.error = f"Invalid output directory: {output_path}"
            self.status = DownloadStatus.FAILED
            logger.error(self.progress.error)
            return self.progress
        
        logger.info(f"Starting new download: {url}")
        
        # Get file info
        file_size, remote_filename = self._get_remote_file_info(url)
        
        # Determine filename
        if not filename:
            filename = remote_filename or url.split("/")[-1] or "download"
        filename = get_safe_filename(filename)
        
        # Setup file paths
        output_file = os.path.join(output_path, filename)
        temp_file = output_file + TEMP_FILE_SUFFIX
        metadata_file = output_file + METADATA_FILE_SUFFIX
        
        # Check range support
        supports_range = self._check_range_support(url)
        
        # Create metadata
        self.metadata = DownloadMetadata(
            url=url,
            filename=filename,
            output_file=output_file,
            total_size=file_size if file_size > 0 else 0,
            downloaded_size=0,
            start_time=time.time(),
            supports_range=supports_range,
            status=DownloadStatus.DOWNLOADING.value
        )
        
        # Save initial metadata
        self._save_metadata(metadata_file)
        
        # Setup progress
        self.progress.total = self.metadata.total_size
        self.progress.status = DownloadStatus.DOWNLOADING
        self.progress.start_time = time.time()
        self.status = DownloadStatus.DOWNLOADING
        self.is_paused = False
        
        # Start download
        self._download_impl(url, temp_file, metadata_file, progress_callback)
        
        return self.progress
    
    def _download_impl(
        self,
        url: str,
        temp_file: str,
        metadata_file: str,
        progress_callback: Optional[Callable] = None,
    ):
        """Internal download implementation."""
        try:
            # Prepare range header jika support
            headers = {}
            start_byte = 0
            
            if self.metadata.supports_range and self.metadata.downloaded_size > 0:
                # Resume dari byte terakhir
                start_byte = self.metadata.downloaded_size
                headers["Range"] = f"bytes={start_byte}-"
                logger.info(f"Resuming from byte {start_byte}")
            
            # Open file untuk append (jika resume) atau write (jika baru)
            mode = "ab" if self.metadata.downloaded_size > 0 else "wb"
            
            with open(temp_file, mode) as f:
                response = self.session.get(
                    url,
                    headers=headers,
                    timeout=self.timeout,
                    stream=True,
                    allow_redirects=True
                )
                
                # Check response status
                if response.status_code == 206:  # 206 Partial Content (resume)
                    logger.info("Server accepted range request (206 Partial Content)")
                elif response.status_code == 200:  # 200 OK (full download)
                    logger.info("Server returned full content (200 OK)")
                    if self.metadata.downloaded_size > 0:
                        logger.warning("Server does not support ranges, re-downloading from start")
                        self.metadata.downloaded_size = 0
                else:
                    response.raise_for_status()
                
                # Download loop
                last_callback_time = time.time()
                
                for chunk in response.iter_content(chunk_size=self.chunk_size):
                    if chunk:
                        f.write(chunk)
                        self.progress.downloaded += len(chunk)
                        self.metadata.downloaded_size += len(chunk)
                        
                        # Calculate metrics
                        current_time = time.time()
                        elapsed = current_time - self.progress.start_time
                        self.progress.elapsed_time = elapsed
                        
                        if elapsed > 0:
                            self.progress.speed = self.progress.downloaded / elapsed
                            self.progress.eta = calculate_eta(
                                self.progress.downloaded,
                                self.progress.total,
                                self.progress.speed
                            )
                        
                        # Save metadata periodically
                        if int(self.progress.downloaded / 10485760) > int(
                            (self.progress.downloaded - len(chunk)) / 10485760
                        ):  # Save setiap 10MB
                            self._save_metadata(metadata_file)
                        
                        # Callback
                        if progress_callback and (current_time - last_callback_time) >= 0.5:
                            progress_callback(self.progress)
                            last_callback_time = current_time
                        
                        # Check pause flag
                        while self.is_paused:
                            self.progress.status = DownloadStatus.PAUSED
                            self._save_metadata(metadata_file)
                            if progress_callback:
                                progress_callback(self.progress)
                            time.sleep(0.1)
                        
                        self.progress.status = DownloadStatus.DOWNLOADING
            
            # Download complete - rename temp file
            if os.path.exists(self.metadata.output_file):
                os.remove(self.metadata.output_file)
            os.rename(temp_file, self.metadata.output_file)
            
            # Update final state
            self.progress.status = DownloadStatus.COMPLETED
            self.progress.elapsed_time = time.time() - self.progress.start_time
            self.status = DownloadStatus.COMPLETED
            self.metadata.status = DownloadStatus.COMPLETED.value
            
            # Save final metadata
            self._save_metadata(metadata_file)
            
            if progress_callback:
                progress_callback(self.progress)
            
            logger.info(f"Download completed: {self.metadata.output_file}")
            logger.info(f"Total time: {format_time(self.progress.elapsed_time)}")
            logger.info(f"Average speed: {format_speed(self.progress.downloaded / self.progress.elapsed_time)}")
            
        except Exception as e:
            self.progress.status = DownloadStatus.FAILED
            self.progress.error = str(e)
            self.status = DownloadStatus.FAILED
            self.metadata.status = DownloadStatus.FAILED.value
            
            self._save_metadata(metadata_file)
            logger.error(f"Download failed: {e}")
    
    def pause(self):
        """Pause download."""
        if self.status == DownloadStatus.DOWNLOADING:
            logger.info("Pausing download...")
            self.is_paused = True
            self.metadata.paused_time = time.time()
    
    def resume(
        self,
        progress_callback: Optional[Callable[[DownloadProgress], None]] = None,
    ) -> DownloadProgress:
        """Resume paused download atau load dari previous session.
        
        Args:
            progress_callback: Progress callback function
            
        Returns:
            DownloadProgress object
        """
        if not self.metadata:
            logger.error("No download metadata found")
            return DownloadProgress()
        
        logger.info(f"Resuming download: {self.metadata.url}")
        
        # Setup paths
        metadata_file = self.metadata.output_file + METADATA_FILE_SUFFIX
        temp_file = self.metadata.output_file + TEMP_FILE_SUFFIX
        
        # Reset state
        self.status = DownloadStatus.DOWNLOADING
        self.is_paused = False
        self.progress.status = DownloadStatus.DOWNLOADING
        self.progress.start_time = time.time()
        
        # Calculate adjusted time
        if self.metadata.paused_time:
            pause_duration = time.time() - self.metadata.paused_time
            self.progress.start_time -= pause_duration
        
        # Continue download
        self._download_impl(
            self.metadata.url,
            temp_file,
            metadata_file,
            progress_callback
        )
        
        return self.progress
    
    def cancel(self):
        """Cancel download."""
        logger.info("Cancelling download...")
        self.status = DownloadStatus.CANCELLED
        self.progress.status = DownloadStatus.CANCELLED
        
        # Delete temp file
        if self.metadata:
            temp_file = self.metadata.output_file + TEMP_FILE_SUFFIX
            if os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                    logger.info(f"Temp file deleted: {temp_file}")
                except Exception as e:
                    logger.error(f"Error deleting temp file: {e}")
    
    def close(self):
        """Close session."""
        if self.session:
            self.session.close()
    
    def __enter__(self):
        """Context manager support."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager cleanup."""
        self.close()
