"""
RK-S98 Screen 3: Desk Clock & System Status Dashboard
"""
import datetime
import psutil
import time
from ..canvas import (
    RKCanvas, CLR_BG, CLR_SURFACE, CLR_BORDER,
    CLR_TEXT_PRI, CLR_TEXT_SEC, CLR_CYAN, CLR_AMBER, CLR_GREEN
)

class ClockStatusWidget:
    """Renders a digital clock, calendar, and uptime telemetry on the 320x172 screen."""
    
    def __init__(self):
        self.boot_time = psutil.boot_time()
        
    def update_and_render(self, canvas: RKCanvas):
        canvas.clear(CLR_BG)
        
        now = datetime.datetime.now()
        
        # 1. Top Header
        canvas.draw.text((12, 8), "DESK CLOCK", font=canvas.font_small, fill=CLR_AMBER)
        canvas.draw.text((80, 8), "•", font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw.text((90, 8), "RK-S98 SYNCHRONIZED", font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw.text((255, 8), "2.4G LINK OK", font=canvas.font_small, fill=CLR_GREEN)
        canvas.draw.line([(12, 24), (308, 24)], fill=CLR_BORDER, width=1)
        
        # 2. Main Clock Card
        canvas.draw_card(12, 32, 296, 128)
        
        # Large Time Display (HH:MM:SS)
        time_str = now.strftime("%H:%M:%S")
        date_str = now.strftime("%A, %d %B %Y").upper()
        
        # Centered bold time
        canvas.draw.text((36, 46), time_str, font=canvas.font_large, fill=CLR_TEXT_PRI)
        canvas.draw.text((38, 86), date_str, font=canvas.font_body, fill=CLR_CYAN)
        
        # Uptime & Host Metrics Divider
        canvas.draw.line([(28, 114), (290, 114)], fill=CLR_BORDER, width=1)
        
        uptime_sec = int(time.time() - self.boot_time)
        hours = uptime_sec // 3600
        mins = (uptime_sec % 3600) // 60
        uptime_str = f"SYSTEM UPTIME: {hours}h {mins}m"
        
        canvas.draw.text((38, 126), uptime_str, font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw.text((200, 126), "PAGE 3 OF 3", font=canvas.font_small, fill=CLR_AMBER)
