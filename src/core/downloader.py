"""Basic single-thread downloader implementation.

KONSEP KERJA HTTP DOWNLOAD:
1. Buka koneksi ke server dengan GET request
2. Read response body dalam chunks
3. Simpan chunks ke file lokal
4. Tutup koneksi

Untuk download besar, kita baca dalam chunks kecil (8KB) untuk:
- Menghemat memory
- Bisa show progress real-time
- Bisa cancel/pause sewaktu-waktu
"""

import os
import time
from typing import Optional, Callable
from datetime import datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .constants import (
    DEFAULT_USER_AGENT,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    RETRY_DELAY,
    DownloadStatus,
)
from ..utils.logger import setup_logger
from ..utils.formatters import format_bytes, format_speed, format_time, calculate_eta
from ..utils.validators import validate_url, validate_directory, get_safe_filename


logger = setup_logger(__name__)


class DownloadProgress:
    """Container untuk tracking download progress."""
    
    def __init__(self):
        self.downloaded = 0  # bytes downloaded
        self.total = 0  # total bytes
        self.speed = 0  # bytes per second
        self.status = DownloadStatus.PENDING
        self.start_time = None
        self.elapsed_time = 0
        self.eta = 0
        self.error = None
    
    def __str__(self) -> str:
        """String representation dari progress."""
        percent = (self.downloaded / self.total * 100) if self.total > 0 else 0
        
        return (
            f"Progress: {percent:.1f}% | "
            f"Downloaded: {format_bytes(self.downloaded)} / {format_bytes(self.total)} | "
            f"Speed: {format_speed(self.speed)} | "
            f"ETA: {format_time(self.eta)} | "
            f"Elapsed: {format_time(self.elapsed_time)}"
        )


class BasicDownloader:
    """Basic single-thread downloader tanpa resume capability.
    
    Karakteristik:
    - Single connection
    - Tidak bisa resume (download dari awal lagi jika interrupted)
    - Simple dan straightforward
    - Cocok untuk file kecil-medium
    
    Usage:
        downloader = BasicDownloader()
        progress = downloader.download(
            url="https://example.com/file.zip",
            output_path="Downloads",
            progress_callback=on_progress
        )
    """
    
    def __init__(self, timeout: int = DEFAULT_TIMEOUT, chunk_size: int = DEFAULT_CHUNK_SIZE):
        """Initialize downloader.
        
        Args:
            timeout: Request timeout in seconds
            chunk_size: Size of each chunk to read in bytes
        """
        self.timeout = timeout
        self.chunk_size = chunk_size
        self.session = self._create_session()
        logger.info(f"BasicDownloader initialized (chunk_size: {chunk_size})")
    
    def _create_session(self) -> requests.Session:
        """Create requests session dengan retry strategy.
        
        Retry strategy:
        - Retry pada connection error, timeout, dll
        - Exponential backoff: 0.1s, 0.2s, 0.4s, dst
        - Max 3 kali retry
        """
        session = requests.Session()
        
        # Setup retry strategy
        retry_strategy = Retry(
            total=MAX_RETRIES,
            status_forcelist=[429, 500, 502, 503, 504],  # Retry pada status ini
            allowed_methods=["GET", "HEAD"],  # Updated: method_whitelist -> allowed_methods
            backoff_factor=0.1,
        )
        
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        
        # Set user agent
        session.headers.update({"User-Agent": DEFAULT_USER_AGENT})
        
        return session
    
    def _get_remote_file_info(self, url: str) -> tuple[int, Optional[str]]:
        """Get remote file size dan filename.
        
        Args:
            url: URL to download
            
        Returns:
            Tuple (file_size, filename)
            file_size: -1 jika tidak bisa determine
            filename: dari Content-Disposition atau URL
        """
        try:
            logger.info(f"Fetching file info for: {url}")
            response = self.session.head(url, timeout=self.timeout, allow_redirects=True)
            response.raise_for_status()
            
            # Get file size dari Content-Length header
            file_size = -1
            if "content-length" in response.headers:
                try:
                    file_size = int(response.headers["content-length"])
                    logger.info(f"Remote file size: {format_bytes(file_size)}")
                except ValueError:
                    logger.warning("Invalid Content-Length header")
            
            # Get filename dari Content-Disposition atau URL
            filename = None
            if "content-disposition" in response.headers:
                disposition = response.headers["content-disposition"]
                if "filename=" in disposition:
                    filename = disposition.split("filename=")[-1].strip('"\'')
            
            return file_size, filename
            
        except requests.RequestException as e:
            logger.error(f"Error fetching file info: {e}")
            return -1, None
    
    def download(
        self,
        url: str,
        output_path: str = "Downloads",
        filename: Optional[str] = None,
        progress_callback: Optional[Callable[[DownloadProgress], None]] = None,
    ) -> DownloadProgress:
        """Download file dari URL.
        
        Args:
            url: URL to download
            output_path: Output directory path
            filename: Custom filename (jika None, extract dari URL)
            progress_callback: Callback function(progress) untuk track progress
            
        Returns:
            DownloadProgress object dengan hasil download
        """
        progress = DownloadProgress()
        
        # Validate input
        if not validate_url(url):
            progress.status = DownloadStatus.FAILED
            progress.error = f"Invalid URL: {url}"
            logger.error(progress.error)
            return progress
        
        if not validate_directory(output_path):
            progress.status = DownloadStatus.FAILED
            progress.error = f"Invalid output directory: {output_path}"
            logger.error(progress.error)
            return progress
        
        logger.info(f"Starting download: {url}")
        logger.info(f"Output directory: {output_path}")
        
        try:
            # Get file info
            file_size, remote_filename = self._get_remote_file_info(url)
            
            # Determine filename
            if not filename:
                filename = remote_filename or url.split("/")[-1] or "download"
            
            filename = get_safe_filename(filename)
            output_file = os.path.join(output_path, filename)
            
            logger.info(f"Output file: {output_file}")
            
            # Check jika file sudah exist
            if os.path.exists(output_file):
                logger.warning(f"File already exists: {output_file}")
                # Bisa add number suffix atau throw error sesuai preference
            
            # Start download
            progress.status = DownloadStatus.DOWNLOADING
            progress.total = file_size if file_size > 0 else 0
            progress.start_time = time.time()
            
            response = self.session.get(
                url,
                timeout=self.timeout,
                stream=True,  # Important: stream=True agar bisa baca chunks
                allow_redirects=True
            )
            response.raise_for_status()
            
            # Update total size dari actual response
            if progress.total == 0 and "content-length" in response.headers:
                progress.total = int(response.headers["content-length"])
            
            logger.info(f"Starting to write file: {format_bytes(progress.total)}")
            
            # Download loop - baca chunks dan simpan ke file
            last_callback_time = time.time()
            
            with open(output_file, "wb") as f:
                for chunk in response.iter_content(chunk_size=self.chunk_size):
                    if chunk:  # Filter out keep-alive new lines
                        f.write(chunk)
                        progress.downloaded += len(chunk)
                        
                        # Calculate speed dan ETA setiap 0.5 detik
                        current_time = time.time()
                        elapsed = current_time - progress.start_time
                        progress.elapsed_time = elapsed
                        
                        if elapsed > 0:
                            progress.speed = progress.downloaded / elapsed
                            progress.eta = calculate_eta(
                                progress.downloaded,
                                progress.total,
                                progress.speed
                            )
                        
                        # Call progress callback
                        if progress_callback and (current_time - last_callback_time) >= 0.5:
                            progress_callback(progress)
                            last_callback_time = current_time
            
            # Download selesai
            progress.status = DownloadStatus.COMPLETED
            progress.elapsed_time = time.time() - progress.start_time
            
            logger.info(f"Download completed: {output_file}")
            logger.info(f"Total time: {format_time(progress.elapsed_time)}")
            logger.info(f"Average speed: {format_speed(progress.downloaded / progress.elapsed_time)}")
            
            if progress_callback:
                progress_callback(progress)
            
            return progress
            
        except requests.RequestException as e:
            progress.status = DownloadStatus.FAILED
            progress.error = f"Request error: {str(e)}"
            logger.error(f"Download failed: {progress.error}")
            return progress
            
        except IOError as e:
            progress.status = DownloadStatus.FAILED
            progress.error = f"IO error: {str(e)}"
            logger.error(f"Download failed: {progress.error}")
            return progress
            
        except Exception as e:
            progress.status = DownloadStatus.FAILED
            progress.error = f"Unexpected error: {str(e)}"
            logger.error(f"Download failed: {progress.error}")
            return progress
    
    def close(self):
        """Close HTTP session."""
        if self.session:
            self.session.close()
            logger.info("Session closed")
    
    def __enter__(self):
        """Context manager support."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager cleanup."""
        self.close()
