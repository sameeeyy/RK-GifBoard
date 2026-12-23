"""
RK-S98 Screen 1: System Telemetry & Resource Monitor Dashboard
"""
import psutil
from collections import deque
from ..canvas import (
    RKCanvas, CLR_BG, CLR_SURFACE, CLR_BORDER,
    CLR_TEXT_PRI, CLR_TEXT_SEC, CLR_CYAN, CLR_AMBER, CLR_GREEN, CLR_RED, CLR_PURPLE
)

class SystemMonitorWidget:
    """Renders real-time CPU, RAM, and Battery telemetry on the 320x172 screen."""
    
    def __init__(self):
        self.cpu_history = deque(maxlen=20)
        for _ in range(20):
            self.cpu_history.append(0.0)
            
    def update_and_render(self, canvas: RKCanvas):
        canvas.clear(CLR_BG)
        
        # 1. Top Navigation / Header Bar
        canvas.draw.text((12, 8), "SYSTEM MONITOR", font=canvas.font_small, fill=CLR_CYAN)
        canvas.draw.text((105, 8), "•", font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw.text((115, 8), "RK-S98 DASHBOARD", font=canvas.font_small, fill=CLR_TEXT_SEC)
        
        # Battery Indicator (Right aligned)
        battery = psutil.sensors_battery()
        bat_pct = battery.percent if battery else 100
        is_charging = battery.power_plugged if battery else True
        bat_color = CLR_GREEN if bat_pct > 25 else CLR_RED
        bat_text = f"⚡ {bat_pct}%" if is_charging else f"🔋 {bat_pct}%"
        canvas.draw.text((260, 8), bat_text, font=canvas.font_small, fill=bat_color)
        
        canvas.draw.line([(12, 24), (308, 24)], fill=CLR_BORDER, width=1)
        
        # 2. CPU Metric (Left Column Card)
        canvas.draw_card(12, 32, 142, 128)
        
        cpu_pct = psutil.cpu_percent(interval=None)
        self.cpu_history.append(cpu_pct)
        
        # Circular Gauge for CPU
        gauge_color = CLR_CYAN if cpu_pct < 70 else (CLR_AMBER if cpu_pct < 90 else CLR_RED)
        canvas.draw_circular_gauge(50, 78, radius=32, pct=cpu_pct / 100.0, fill_color=gauge_color, thickness=7)
        
        # CPU Value in Gauge Center
        canvas.draw.text((36, 70), f"{int(cpu_pct)}%", font=canvas.font_title, fill=CLR_TEXT_PRI)
        
        # CPU Details Label
        canvas.draw.text((92, 50), "CPU", font=canvas.font_small, fill=CLR_TEXT_SEC)
        cpu_count = psutil.cpu_count(logical=True)
        canvas.draw.text((92, 66), f"{cpu_count} THREADS", font=canvas.font_small, fill=CLR_TEXT_PRI)
        
        freq = psutil.cpu_freq()
        ghz = f"{freq.current / 1000.0:.1f} GHz" if freq else "Active"
        canvas.draw.text((92, 82), ghz, font=canvas.font_small, fill=CLR_CYAN)
        
        # CPU Sparkline Graph
        canvas.draw.text((20, 118), "HISTORY", font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw_sparkline(70, 118, 74, 28, list(self.cpu_history), color=gauge_color)
        
        # 3. Memory & Storage (Right Column Card)
        canvas.draw_card(164, 32, 144, 128)
        
        mem = psutil.virtual_memory()
        mem_pct = mem.percent
        used_gb = mem.used / (1024 ** 3)
        total_gb = mem.total / (1024 ** 3)
        
        canvas.draw.text((176, 42), "RAM USAGE", font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw.text((255, 42), f"{mem_pct:.0f}%", font=canvas.font_small, fill=CLR_AMBER)
        canvas.draw_progress_bar(176, 58, 120, 8, mem_pct / 100.0, fill_color=CLR_AMBER)
        canvas.draw.text((176, 70), f"{used_gb:.1f} / {total_gb:.1f} GB", font=canvas.font_small, fill=CLR_TEXT_PRI)
        
        canvas.draw.line([(176, 90), (296, 90)], fill=CLR_BORDER, width=1)
        
        # Disk Usage
        disk = psutil.disk_usage('/')
        disk_pct = disk.percent
        canvas.draw.text((176, 98), "DISK (C:)", font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw.text((255, 98), f"{disk_pct:.0f}%", font=canvas.font_small, fill=CLR_PURPLE)
        canvas.draw_progress_bar(176, 114, 120, 8, disk_pct / 100.0, fill_color=CLR_PURPLE)
        
        free_gb = disk.free / (1024 ** 3)
        canvas.draw.text((176, 126), f"{free_gb:.0f} GB FREE", font=canvas.font_small, fill=CLR_TEXT_PRI)
