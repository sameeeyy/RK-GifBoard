"""
RK-S98 Display Subsystem - 320x172 Offscreen Canvas Compositor
"""
import math
from typing import List, Tuple, Optional
from PIL import Image, ImageDraw, ImageFont

PANEL_WIDTH = 320
PANEL_HEIGHT = 172

# Color Palette (Dark Theme with Vibrant Cyber Accents)
CLR_BG = (13, 15, 18)          # Deep Obsidian
CLR_SURFACE = (22, 26, 32)     # Surface Card
CLR_BORDER = (38, 44, 54)      # Card Outline
CLR_TEXT_PRI = (245, 247, 250) # Primary Text
CLR_TEXT_SEC = (140, 150, 165) # Secondary/Muted Text
CLR_CYAN = (0, 229, 255)       # Cyan Accent
CLR_AMBER = (255, 145, 0)      # Amber Accent
CLR_GREEN = (0, 230, 118)      # Neon Green Accent
CLR_PURPLE = (213, 0, 249)     # Electric Violet Accent
CLR_RED = (255, 23, 68)        # Warning Red


class RKCanvas:
    """Manages an off-screen drawing buffer matching the 320x172 RK-S98 screen."""
    
    def __init__(self):
        self.image = Image.new("RGB", (PANEL_WIDTH, PANEL_HEIGHT), CLR_BG)
        self.draw = ImageDraw.Draw(self.image)
        
        # Load system fonts with fallback
        try:
            self.font_title = ImageFont.truetype("segoeui.ttf", 16)
            self.font_large = ImageFont.truetype("segoeuib.ttf", 28)
            self.font_body = ImageFont.truetype("segoeui.ttf", 12)
            self.font_small = ImageFont.truetype("segoeui.ttf", 10)
        except IOError:
            self.font_title = ImageFont.load_default()
            self.font_large = ImageFont.load_default()
            self.font_body = ImageFont.load_default()
            self.font_small = ImageFont.load_default()
            
    def clear(self, color: Tuple[int, int, int] = CLR_BG):
        """Reset the canvas background."""
        self.draw.rectangle([0, 0, PANEL_WIDTH, PANEL_HEIGHT], fill=color)
        
    def draw_card(self, x: int, y: int, w: int, h: int, radius: int = 8, fill=CLR_SURFACE, outline=CLR_BORDER):
        """Draw a rounded glassmorphism container."""
        self.draw.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=fill, outline=outline, width=1)
        
    def draw_progress_bar(
        self,
        x: int, y: int, w: int, h: int,
        pct: float,
        fill_color: Tuple[int, int, int] = CLR_CYAN,
        bg_color: Tuple[int, int, int] = CLR_BORDER,
        radius: int = 3
    ):
        """Draw a sleek pill-shaped progress bar."""
        pct = max(0.0, min(1.0, pct))
        self.draw.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=bg_color)
        fill_w = int(w * pct)
        if fill_w > radius * 2:
            self.draw.rounded_rectangle([x, y, x + fill_w, y + h], radius=radius, fill=fill_color)
            
    def draw_circular_gauge(
        self,
        cx: int, cy: int,
        radius: int,
        pct: float,
        fill_color: Tuple[int, int, int] = CLR_CYAN,
        bg_color: Tuple[int, int, int] = CLR_BORDER,
        thickness: int = 6
    ):
        """Draw an arc gauge for telemetry metrics."""
        pct = max(0.0, min(1.0, pct))
        bbox = [cx - radius, cy - radius, cx + radius, cy + radius]
        # 240-degree arc from 150 deg to 390 deg
        start_angle = 135
        total_span = 270
        end_angle = start_angle + total_span
        
        # Background track
        self.draw.arc(bbox, start=start_angle, end=end_angle, fill=bg_color, width=thickness)
        
        # Active arc
        active_end = start_angle + int(total_span * pct)
        if active_end > start_angle:
            self.draw.arc(bbox, start=start_angle, end=active_end, fill=fill_color, width=thickness)
            
    def draw_sparkline(
        self,
        x: int, y: int, w: int, h: int,
        points: List[float],
        color: Tuple[int, int, int] = CLR_CYAN
    ):
        """Draw a miniature sparkline graph for historical stats."""
        if len(points) < 2:
            return
        min_v = min(points)
        max_v = max(points)
        v_span = max(1.0, max_v - min_v)
        
        coords = []
        step = w / (len(points) - 1)
        for i, val in enumerate(points):
            px = x + (i * step)
            py = y + h - (((val - min_v) / v_span) * h)
            coords.append((px, py))
            
        self.draw.line(coords, fill=color, width=2)
        
    def to_rgb565(self) -> bytes:
        """
        Converts the current 320x172 RGB888 image to 16-bit RGB565 big-endian bytes (rol cx, 8).
        Total size = 320 * 172 * 2 = 110,080 bytes.
        """
        raw = self.image.convert("RGB").tobytes()
        out = bytearray(PANEL_WIDTH * PANEL_HEIGHT * 2)
        j = 0
        for i in range(0, len(raw), 3):
            r = raw[i] >> 3
            g = raw[i + 1] >> 2
            b = raw[i + 2] >> 3
            # 16-bit RGB565 in Big-Endian order: (r << 11) | (g << 5) | b
            val = (r << 11) | (g << 5) | b
            out[j] = (val >> 8) & 0xFF
            out[j + 1] = val & 0xFF
            j += 2
        return bytes(out)
        
    def to_chunks(self, chunk_size: int = 512) -> List[bytes]:
        """Split RGB565 buffer into chunk segments for HID page transmission."""
        data = self.to_rgb565()
        return [data[i:i + chunk_size] for i in range(0, len(data), chunk_size)]
