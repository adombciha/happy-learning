"""Isolated M2 computer vision supervisor and attention engine package.

IMPORTANT: Importing this package MUST NOT eagerly import cv2, mediapipe, or numpy
so M1 and unit tests with mocked workers can inspect and run without heavy ML libs.
"""

from __future__ import annotations

from app.vision.attention_engine import AttentionEngine
from app.vision.manager import VisionManager

__all__ = ["AttentionEngine", "VisionManager"]
