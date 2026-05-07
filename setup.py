"""Setup configuration untuk Download Manager package."""

from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="download-manager",
    version="0.1.0",
    author="Your Name",
    author_email="your.email@example.com",
    description="A powerful multi-threaded download manager like IDM",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/yourusername/download-manager",
    packages=find_packages(),
    classifiers=[
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Development Status :: 3 - Alpha",
        "Environment :: X11 Applications :: Qt",
        "Intended Audience :: End Users/Desktop",
        "Topic :: Communications :: File Sharing",
    ],
    python_requires=">=3.9",
    install_requires=[
        "requests>=2.31.0",
        "PyQt6>=6.6.0",
        "colorlog>=6.7.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.4.0",
            "pytest-asyncio>=0.21.0",
            "black>=23.0.0",
            "flake8>=6.0.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "download-manager=src.main:main",
        ],
    },
)
