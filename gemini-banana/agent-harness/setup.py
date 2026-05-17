from setuptools import setup, find_namespace_packages

setup(
    name="cli-anything-gemini",
    version="0.1.0",
    description="Click-based CLI wrapping HanaokaYuzu/Gemini-API for agent-callable chat + image generation.",
    license="AGPL-3.0",
    packages=find_namespace_packages(include=["cli_anything.*"]),
    package_data={
        "cli_anything.gemini": ["skills/*.md"],
    },
    include_package_data=True,
    install_requires=[
        "click>=8.0.0",
        "prompt-toolkit>=3.0.0",
        "gemini-webapi>=2.0.0",
    ],
    entry_points={
        "console_scripts": [
            "cli-anything-gemini=cli_anything.gemini.gemini_cli:cli",
        ],
    },
    python_requires=">=3.10",
)
