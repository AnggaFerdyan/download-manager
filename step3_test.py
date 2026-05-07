"""Test script untuk Step 3 - Segmented Multi-Thread Downloader

Demonstrasi:
1. Multi-thread segment download (4 threads default)
2. Progress tracking per segment
3. Kecepatan lebih cepat dibanding single-thread

Usage:
  python step3_test.py <url> <output_path> [segment_count]

Examples:
  python step3_test.py "https://httpbin.org/bytes/10485760" "Downloads"
  python step3_test.py "https://httpbin.org/bytes/10485760" "Downloads" 8
"""

import sys
import os
import time

project_root = os.path.dirname(__file__)
sys.path.insert(0, project_root)

from src.core.segmented_downloader import SegmentedDownloader
from src.utils.formatters import get_progress_bar, format_time


def print_progress(progress):
    """Print progress."""
    bar = get_progress_bar(progress.downloaded, progress.total)
    print(f"\r{bar} | {progress}", end="", flush=True)


def main():
    """Main function."""
    if len(sys.argv) < 3:
        print("Usage: python step3_test.py <url> <output_path> [segment_count]")
        print()
        print("Examples:")
        print('  python step3_test.py "https://httpbin.org/bytes/10485760" "Downloads"')
        print('  python step3_test.py "https://httpbin.org/bytes/10485760" "Downloads" 8')
        sys.exit(1)
    
    url = sys.argv[1]
    output_path = sys.argv[2]
    segment_count = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    
    print(f"Segmented Download Manager - STEP 3")
    print(f"=" * 60)
    print(f"URL: {url}")
    print(f"Output: {output_path}")
    print(f"Segments: {segment_count}")
    print(f"=" * 60)
    print()
    
    downloader = SegmentedDownloader(segment_count=segment_count)
    try:
        start_time = time.time()
        
        progress = downloader.download(
            url=url,
            output_path=output_path,
            progress_callback=print_progress
        )
        
        elapsed = time.time() - start_time
        
        print()
        print()
        print(f"=" * 60)
        print(f"Status: {progress.status.value}")
        print(f"Downloaded: {progress.downloaded} bytes")
        print(f"Total: {progress.total} bytes")
        print(f"Time: {format_time(elapsed)}")
        print(f"Segments: {segment_count}")
        print(f"Speed: {progress.speed / 1024:.2f} KB/s")
        
        if progress.error:
            print(f"Error: {progress.error}")
        
        print(f"=" * 60)
        
    finally:
        downloader.close()


if __name__ == "__main__":
    main()
