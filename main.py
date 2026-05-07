"""Main entry point untuk Download Manager GUI application."""

import sys
import os

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon

from src.ui.main_window import MainWindow
from src.utils.logger import setup_logger


logger = setup_logger(__name__)


def main():
    """Main application entry point."""
    logger.info("Starting Download Manager GUI")
    
    # Create application
    app = QApplication(sys.argv)
    
    # Set application properties
    app.setApplicationName("Download Manager")
    app.setApplicationVersion("0.1.0")
    
    # Create and show main window
    window = MainWindow()
    window.show()
    
    logger.info("Main window shown")
    
    # Run application
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
