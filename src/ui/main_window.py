"""Main window untuk Download Manager GUI dengan PyQt6.

Features:
- Add download URL
- Download list dengan progress bars
- Start/Pause/Resume/Cancel buttons
- Settings dialog
- Real-time progress updates
- Status bar dengan speed & ETA
"""

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLineEdit, QListWidget, QListWidgetItem,
    QLabel, QSpinBox, QComboBox, QMessageBox, QFileDialog,
    QMenu, QMenuBar, QStatusBar
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize
from PyQt6.QtGui import QIcon, QFont
import os
import time
from typing import Dict, Optional

from ..core import (
    BasicDownloader,
    ResumableDownloader,
    SegmentedDownloader,
    DownloadProgress
)
from ..core.constants import DownloadStatus, DEFAULT_SEGMENT_COUNT
from ..utils.logger import setup_logger
from ..utils.formatters import format_bytes, format_speed, format_time, get_progress_bar


logger = setup_logger(__name__)


class DownloadThread(QThread):
    """Worker thread untuk download, emit signals untuk UI update.
    
    Signals:
        progress_updated: Emitted setiap kali progress berubah
        download_completed: Emitted saat download selesai
        download_error: Emitted jika ada error
    """
    
    progress_updated = pyqtSignal(int, str)  # (item_id, progress_str)
    download_completed = pyqtSignal(int, str)  # (item_id, message)
    download_error = pyqtSignal(int, str)  # (item_id, error_msg)
    
    def __init__(
        self,
        item_id: int,
        url: str,
        output_path: str,
        downloader_type: str = "resumable",
        segment_count: int = DEFAULT_SEGMENT_COUNT,
    ):
        """Initialize download thread.
        
        Args:
            item_id: ID untuk track item
            url: URL to download
            output_path: Output directory
            downloader_type: "basic", "resumable", atau "segmented"
            segment_count: Segment count untuk segmented downloader
        """
        super().__init__()
        self.item_id = item_id
        self.url = url
        self.output_path = output_path
        self.downloader_type = downloader_type
        self.segment_count = segment_count
        self.downloader = None
        self.is_paused = False
        self.is_cancelled = False
    
    def run(self):
        """Run download dalam thread."""
        try:
            logger.info(f"Starting download (item={self.item_id}): {self.url}")
            
            # Create appropriate downloader
            if self.downloader_type == "basic":
                self.downloader = BasicDownloader()
            elif self.downloader_type == "segmented":
                self.downloader = SegmentedDownloader(self.segment_count)
            else:  # resumable (default)
                self.downloader = ResumableDownloader()
            
            # Download dengan progress callback
            progress = self.downloader.download(
                url=self.url,
                output_path=self.output_path,
                progress_callback=self._on_progress
            )
            
            if progress.status == DownloadStatus.COMPLETED:
                self.download_completed.emit(
                    self.item_id,
                    f"✓ Completed: {format_bytes(progress.downloaded)}"
                )
            else:
                self.download_error.emit(
                    self.item_id,
                    f"Failed: {progress.error}"
                )
                
        except Exception as e:
            logger.error(f"Download error (item={self.item_id}): {e}")
            self.download_error.emit(self.item_id, f"Error: {str(e)}")
        finally:
            if self.downloader:
                self.downloader.close()
    
    def _on_progress(self, progress: DownloadProgress):
        """Progress callback dari downloader."""
        # Format progress string
        percent = (progress.downloaded / progress.total * 100) if progress.total > 0 else 0
        bar = get_progress_bar(progress.downloaded, progress.total, width=30)
        
        progress_str = (
            f"{bar} | "
            f"{percent:.1f}% | "
            f"{format_bytes(progress.downloaded)} / {format_bytes(progress.total)} | "
            f"Speed: {format_speed(progress.speed)} | "
            f"ETA: {format_time(progress.eta)}"
        )
        
        self.progress_updated.emit(self.item_id, progress_str)
    
    def pause(self):
        """Pause download."""
        if self.downloader and hasattr(self.downloader, 'pause'):
            self.downloader.pause()
            self.is_paused = True
            logger.info(f"Paused (item={self.item_id})")
    
    def resume(self):
        """Resume paused download."""
        if self.downloader and hasattr(self.downloader, 'resume'):
            self.downloader.resume(progress_callback=self._on_progress)
            self.is_paused = False
            logger.info(f"Resumed (item={self.item_id})")
    
    def cancel(self):
        """Cancel download."""
        if self.downloader and hasattr(self.downloader, 'cancel'):
            self.downloader.cancel()
        self.is_cancelled = True
        logger.info(f"Cancelled (item={self.item_id})")


class DownloadItemWidget(QWidget):
    """Widget untuk single download item."""
    
    def __init__(self, item_id: int, url: str):
        """Initialize download item.
        
        Args:
            item_id: Unique item ID
            url: Download URL
        """
        super().__init__()
        self.item_id = item_id
        self.url = url
        self.thread: Optional[DownloadThread] = None
        
        # Layout
        layout = QVBoxLayout()
        
        # URL label
        url_label = QLabel(f"URL: {url}")
        url_label.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(url_label)
        
        # Progress bar
        self.progress_label = QLabel("Pending...")
        layout.addWidget(self.progress_label)
        
        # Buttons
        button_layout = QHBoxLayout()
        
        self.start_btn = QPushButton("Start")
        self.pause_btn = QPushButton("Pause")
        self.cancel_btn = QPushButton("Cancel")
        
        self.pause_btn.setEnabled(False)
        
        button_layout.addWidget(self.start_btn)
        button_layout.addWidget(self.pause_btn)
        button_layout.addWidget(self.cancel_btn)
        
        layout.addLayout(button_layout)
        layout.addSpacing(10)
        
        self.setLayout(layout)
    
    def update_progress(self, progress_str: str):
        """Update progress display."""
        self.progress_label.setText(progress_str)
    
    def set_completed(self, message: str):
        """Mark as completed."""
        self.progress_label.setText(f"✓ {message}")
        self.start_btn.setEnabled(False)
        self.pause_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
    
    def set_error(self, error_msg: str):
        """Mark as error."""
        self.progress_label.setText(f"✗ {error_msg}")
        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)


class MainWindow(QMainWindow):
    """Main window untuk Download Manager.
    
    Features:
    - Add download URL
    - Download list
    - Real-time progress
    - Download management (pause/resume/cancel)
    - Settings
    """
    
    def __init__(self):
        """Initialize main window."""
        super().__init__()
        self.setWindowTitle("Download Manager")
        self.setGeometry(100, 100, 1000, 600)
        
        # State
        self.download_items: Dict[int, (DownloadItemWidget, DownloadThread)] = {}
        self.next_item_id = 0
        
        # Setup UI
        self._setup_ui()
        self._connect_signals()
        
        logger.info("MainWindow initialized")
    
    def _setup_ui(self):
        """Setup UI components."""
        # Central widget
        central = QWidget()
        self.setCentralWidget(central)
        
        layout = QVBoxLayout(central)
        
        # Input section
        input_layout = QHBoxLayout()
        
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Enter download URL...")
        input_layout.addWidget(self.url_input)
        
        self.downloader_combo = QComboBox()
        self.downloader_combo.addItems(["Resumable", "Segmented", "Basic"])
        input_layout.addWidget(QLabel("Type:"))
        input_layout.addWidget(self.downloader_combo)
        
        self.segment_spin = QSpinBox()
        self.segment_spin.setMinimum(1)
        self.segment_spin.setMaximum(16)
        self.segment_spin.setValue(DEFAULT_SEGMENT_COUNT)
        input_layout.addWidget(QLabel("Segments:"))
        input_layout.addWidget(self.segment_spin)
        
        self.add_btn = QPushButton("Add Download")
        input_layout.addWidget(self.add_btn)
        
        layout.addLayout(input_layout)
        
        # Download list
        layout.addWidget(QLabel("Downloads:"))
        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)
        
        # Status bar
        self.statusBar().showMessage("Ready")
        
        # Menu bar
        self._setup_menu()
    
    def _setup_menu(self):
        """Setup menu bar."""
        menubar = self.menuBar()
        
        # File menu
        file_menu = menubar.addMenu("File")
        file_menu.addAction("Open Folder", self._open_folder)
        file_menu.addAction("Clear History", self._clear_history)
        file_menu.addSeparator()
        file_menu.addAction("Exit", self.close)
        
        # Help menu
        help_menu = menubar.addMenu("Help")
        help_menu.addAction("About", self._show_about)
        help_menu.addAction("Documentation", self._show_documentation)
    
    def _connect_signals(self):
        """Connect UI signals."""
        self.add_btn.clicked.connect(self._add_download)
        self.url_input.returnPressed.connect(self._add_download)
    
    def _add_download(self):
        """Add new download."""
        url = self.url_input.text().strip()
        
        if not url:
            QMessageBox.warning(self, "Invalid Input", "Please enter a URL")
            return
        
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        
        # Create item widget
        item_id = self.next_item_id
        self.next_item_id += 1
        
        item_widget = DownloadItemWidget(item_id, url)
        list_item = QListWidgetItem()
        list_item.setSizeHint(item_widget.sizeHint())
        
        self.list_widget.addItem(list_item)
        self.list_widget.setItemWidget(list_item, item_widget)
        
        self.download_items[item_id] = (item_widget, None)
        
        # Connect buttons
        downloader_type = self.downloader_combo.currentText().lower()
        segment_count = self.segment_spin.value()
        output_path = os.path.expanduser("~/Downloads")
        
        item_widget.start_btn.clicked.connect(
            lambda: self._start_download(item_id, url, downloader_type, segment_count, output_path)
        )
        item_widget.pause_btn.clicked.connect(
            lambda: self._pause_download(item_id)
        )
        item_widget.cancel_btn.clicked.connect(
            lambda: self._cancel_download(item_id)
        )
        
        # Clear input
        self.url_input.clear()
        self.url_input.setFocus()
        
        self.statusBar().showMessage(f"Added download #{item_id}")
    
    def _start_download(
        self,
        item_id: int,
        url: str,
        downloader_type: str,
        segment_count: int,
        output_path: str,
    ):
        """Start download."""
        item_widget, _ = self.download_items[item_id]
        
        # Create download thread
        thread = DownloadThread(
            item_id=item_id,
            url=url,
            output_path=output_path,
            downloader_type=downloader_type,
            segment_count=segment_count,
        )
        
        # Connect signals
        thread.progress_updated.connect(self._on_progress_updated)
        thread.download_completed.connect(self._on_download_completed)
        thread.download_error.connect(self._on_download_error)
        
        # Store thread
        self.download_items[item_id] = (item_widget, thread)
        
        # Update UI
        item_widget.start_btn.setEnabled(False)
        item_widget.pause_btn.setEnabled(True)
        item_widget.progress_label.setText("Starting...")
        
        # Start thread
        thread.start()
        
        self.statusBar().showMessage(f"Download #{item_id} started")
    
    def _pause_download(self, item_id: int):
        """Pause download."""
        _, thread = self.download_items[item_id]
        if thread:
            thread.pause()
            self.statusBar().showMessage(f"Download #{item_id} paused")
    
    def _cancel_download(self, item_id: int):
        """Cancel download."""
        _, thread = self.download_items[item_id]
        if thread:
            thread.cancel()
            thread.wait()
            self.statusBar().showMessage(f"Download #{item_id} cancelled")
    
    def _on_progress_updated(self, item_id: int, progress_str: str):
        """Handle progress update."""
        item_widget, _ = self.download_items[item_id]
        item_widget.update_progress(progress_str)
    
    def _on_download_completed(self, item_id: int, message: str):
        """Handle download completion."""
        item_widget, _ = self.download_items[item_id]
        item_widget.set_completed(message)
        self.statusBar().showMessage(f"Download #{item_id} completed")
    
    def _on_download_error(self, item_id: int, error_msg: str):
        """Handle download error."""
        item_widget, _ = self.download_items[item_id]
        item_widget.set_error(error_msg)
        self.statusBar().showMessage(f"Download #{item_id} error: {error_msg}")
    
    def _open_folder(self):
        """Open Downloads folder."""
        import subprocess
        download_folder = os.path.expanduser("~/Downloads")
        try:
            if os.name == 'nt':  # Windows
                os.startfile(download_folder)
            elif os.name == 'posix':  # Linux/Mac
                subprocess.Popen(['xdg-open', download_folder])
        except Exception as e:
            logger.error(f"Error opening folder: {e}")
            QMessageBox.warning(self, "Error", f"Could not open folder: {e}")
    
    def _clear_history(self):
        """Clear download history."""
        reply = QMessageBox.question(
            self,
            "Clear History",
            "Remove all completed downloads from list?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.list_widget.clear()
            self.download_items.clear()
    
    def _show_about(self):
        """Show about dialog."""
        QMessageBox.information(
            self,
            "About Download Manager",
            "Download Manager v0.1.0\n\n"
            "A powerful download manager with:\n"
            "• Multi-thread support\n"
            "• Pause/Resume capability\n"
            "• Speed limiting\n\n"
            "© 2026 Open Source"
        )
    
    def _show_documentation(self):
        """Show documentation."""
        QMessageBox.information(
            self,
            "Documentation",
            "Download Manager Features:\n\n"
            "1. Resumable Downloads - Pause and resume anytime\n"
            "2. Segmented Downloads - Multi-thread for speed\n"
            "3. Progress Tracking - Real-time speed and ETA\n\n"
            "Select downloader type before adding URL."
        )
    
    def closeEvent(self, event):
        """Handle window close."""
        # Wait untuk semua threads selesai
        for item_id, (_, thread) in self.download_items.items():
            if thread and thread.isRunning():
                thread.wait(timeout=5000)
        
        event.accept()
        logger.info("MainWindow closed")
