"""CLI test script untuk Step 1 - Basic Downloader

Run: python step1_test.py <url>

Contoh:
python step1_test.py "https://www.python.org/ftp/python/3.11.7/python-3.11.7-amd64.exe"
"""

import sys
import os
from pathlib import Path

# Add project root to path
project_root = os.path.dirname(__file__)
sys.path.insert(0, project_root)

from src.core.downloader import BasicDownloader, DownloadProgress
from src.utils.formatters import get_progress_bar


def print_progress(progress: DownloadProgress):
    """Print progress dengan format yang nice."""
    bar = get_progress_bar(progress.downloaded, progress.total)
    print(f"\r{bar} | {progress}", end="", flush=True)


def main():
    """Test basic downloader."""
    if len(sys.argv) < 2:
        print("Usage: python step1_test.py <url> [output_path]")
        print("\nExample:")
        print('  python step1_test.py "https://example.com/file.zip"')
        print('  python step1_test.py "https://example.com/file.zip" "C:\\Downloads"')
        sys.exit(1)
    
    url = sys.argv[1]
    output_path = sys.argv[2] if len(sys.argv) > 2 else "Downloads"
    
    print(f"Download Manager - Step 1: Basic Downloader")
    print(f"=" * 60)
    print(f"URL: {url}")
    print(f"Output: {output_path}")
    print(f"=" * 60)
    print()
    
    # Create downloader dan download
    downloader = BasicDownloader()
    
    try:
        progress = downloader.download(
            url=url,
            output_path=output_path,
            progress_callback=print_progress
        )
        
        print()  # New line setelah progress bar
        print()
        print(f"=" * 60)
        print(f"Status: {progress.status.value}")
        print(f"Downloaded: {progress.downloaded} bytes")
        print(f"Total: {progress.total} bytes")
        print(f"Total time: {progress.elapsed_time:.2f} seconds")
        
        if progress.error:
            print(f"Error: {progress.error}")
        print(f"=" * 60)
        
    finally:
        downloader.close()


if __name__ == "__main__":
    main()
