"""Test script untuk Step 2 - Resumable Downloader

Features:
1. Download dengan pause capability
2. Metadata persistence (.meta file)
3. HTTP Range request support
4. Resume dari previous session

Usage:
  python step2_test.py download <url> <output_path>
  python step2_test.py resume <metadata_file>
  python step2_test.py interactive <url> <output_path>
"""

import sys
import os
import time
from pathlib import Path

project_root = os.path.dirname(__file__)
sys.path.insert(0, project_root)

from src.core.resumable_downloader import ResumableDownloader
from src.core.constants import DownloadStatus
from src.utils.formatters import get_progress_bar


def print_progress(progress):
    """Print progress dengan format yang nice."""
    bar = get_progress_bar(progress.downloaded, progress.total)
    print(f"\r{bar} | {progress}", end="", flush=True)


def cmd_download(url: str, output_path: str):
    """Download file tanpa pause."""
    print(f"Resumable Download Manager - STEP 2")
    print(f"=" * 60)
    print(f"URL: {url}")
    print(f"Output: {output_path}")
    print(f"Mode: Full download (no pause)")
    print(f"=" * 60)
    print()
    
    downloader = ResumableDownloader()
    try:
        progress = downloader.download(
            url=url,
            output_path=output_path,
            progress_callback=print_progress
        )
        
        print()
        print()
        print(f"=" * 60)
        print(f"Status: {progress.status.value}")
        print(f"Downloaded: {progress.downloaded} bytes")
        print(f"Total: {progress.total} bytes")
        print(f"Time: {progress.elapsed_time:.2f}s")
        if progress.error:
            print(f"Error: {progress.error}")
        print(f"=" * 60)
        
    finally:
        downloader.close()


def cmd_interactive(url: str, output_path: str):
    """Interactive mode: download, pause, resume."""
    print(f"Resumable Download Manager - STEP 2 (Interactive)")
    print(f"=" * 60)
    print(f"URL: {url}")
    print(f"Output: {output_path}")
    print(f"Mode: Interactive (pause/resume)")
    print(f"Commands: 'p' = pause, 'r' = resume, 'c' = cancel, 'q' = quit")
    print(f"=" * 60)
    print()
    
    downloader = ResumableDownloader()
    try:
        # Start download
        import threading
        
        download_thread = threading.Thread(
            target=downloader.download,
            kwargs={
                "url": url,
                "output_path": output_path,
                "progress_callback": print_progress
            }
        )
        download_thread.daemon = True
        download_thread.start()
        
        # Interactive loop
        while downloader.status == DownloadStatus.DOWNLOADING:
            try:
                cmd = input("\n> ").lower().strip()
                
                if cmd == "p":
                    downloader.pause()
                    print("Download paused. Type 'r' to resume.")
                    
                elif cmd == "r":
                    if downloader.is_paused:
                        # Resume dalam thread baru
                        resume_thread = threading.Thread(
                            target=downloader.resume,
                            kwargs={"progress_callback": print_progress}
                        )
                        resume_thread.daemon = True
                        resume_thread.start()
                    else:
                        print("Download is not paused.")
                
                elif cmd == "c":
                    downloader.cancel()
                    print("Download cancelled.")
                    break
                
                elif cmd == "q":
                    break
                
                else:
                    print("Invalid command. Try: p, r, c, q")
                    
            except EOFError:
                break
        
        download_thread.join(timeout=60)
        
        print()
        print()
        print(f"=" * 60)
        print(f"Status: {downloader.status.value}")
        print(f"Downloaded: {downloader.progress.downloaded} bytes")
        print(f"Total: {downloader.progress.total} bytes")
        if downloader.progress.error:
            print(f"Error: {downloader.progress.error}")
        print(f"=" * 60)
        
    finally:
        downloader.close()


def main():
    """Main function."""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python step2_test.py download <url> <output_path>")
        print("  python step2_test.py interactive <url> <output_path>")
        print()
        print("Example:")
        print('  python step2_test.py download "https://httpbin.org/bytes/1048576" "Downloads"')
        print('  python step2_test.py interactive "https://httpbin.org/bytes/1048576" "Downloads"')
        sys.exit(1)
    
    mode = sys.argv[1].lower()
    
    if mode == "download":
        if len(sys.argv) < 4:
            print("Usage: python step2_test.py download <url> <output_path>")
            sys.exit(1)
        url = sys.argv[2]
        output_path = sys.argv[3]
        cmd_download(url, output_path)
        
    elif mode == "interactive":
        if len(sys.argv) < 4:
            print("Usage: python step2_test.py interactive <url> <output_path>")
            sys.exit(1)
        url = sys.argv[2]
        output_path = sys.argv[3]
        cmd_interactive(url, output_path)
        
    else:
        print(f"Unknown mode: {mode}")
        print("Valid modes: download, interactive")
        sys.exit(1)


if __name__ == "__main__":
    main()
