"""Validators untuk URL dan path"""
import os
from urllib.parse import urlparse


def validate_url(url: str) -> bool:
    """Validate if URL is valid.
    
    Args:
        url: URL string to validate
        
    Returns:
        True if valid, False otherwise
    """
    if not url:
        return False
    
    try:
        result = urlparse(url)
        return all([result.scheme in ["http", "https"], result.netloc])
    except Exception:
        return False


def get_filename_from_url(url: str) -> str:
    """Extract filename from URL.
    
    Args:
        url: URL string
        
    Returns:
        Filename or "download" jika tidak bisa diparsing
    """
    try:
        path = urlparse(url).path
        filename = os.path.basename(path)
        return filename if filename else "download"
    except Exception:
        return "download"


def validate_directory(path: str) -> bool:
    """Validate if directory exists and writable.
    
    Args:
        path: Directory path
        
    Returns:
        True if valid, False otherwise
    """
    if not os.path.exists(path):
        try:
            os.makedirs(path)
            return True
        except Exception:
            return False
    
    return os.path.isdir(path) and os.access(path, os.W_OK)


def get_safe_filename(filename: str) -> str:
    """Get safe filename by removing invalid characters.
    
    Args:
        filename: Original filename
        
    Returns:
        Safe filename
    """
    invalid_chars = r'<>:"|?*'
    for char in invalid_chars:
        filename = filename.replace(char, "_")
    return filename
