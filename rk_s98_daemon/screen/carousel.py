"""
RK-S98 Screen Carousel & State Machine
Manages active dashboard screen index, transitions, and context actions.
"""
import time
from typing import List
from .canvas import RKCanvas, PANEL_WIDTH, PANEL_HEIGHT
from .widgets.system_monitor import SystemMonitorWidget
from .widgets.now_playing import NowPlayingWidget
from .widgets.clock_status import ClockStatusWidget


class ScreenCarousel:
    """Carousel state machine for the 320x172 RK-S98 screen."""
    
    def __init__(self):
        self.widget_system = SystemMonitorWidget()
        self.widget_media = NowPlayingWidget()
        self.widget_clock = ClockStatusWidget()
        
        self.screens = [
            ("System Monitor", self.widget_system),
            ("Now Playing", self.widget_media),
            ("Desk Clock", self.widget_clock),
        ]
        
        self.current_index = 0
        self.last_switch_time = 0.0
        
    @property
    def current_screen_name(self) -> str:
        return self.screens[self.current_index][0]
        
    def next_screen(self):
        """Cycle to the next screen (Knob Clockwise)."""
        self.current_index = (self.current_index + 1) % len(self.screens)
        self.last_switch_time = time.time()
        print(f"[CAROUSEL] 🔄 Switched to: {self.current_screen_name}")
        
    def prev_screen(self):
        """Cycle to the previous screen (Knob Counter-Clockwise)."""
        self.current_index = (self.current_index - 1) % len(self.screens)
        self.last_switch_time = time.time()
        print(f"[CAROUSEL] 🔄 Switched to: {self.current_screen_name}")
        
    def trigger_action(self):
        """Context action when knob is pressed/clicked."""
        name, widget = self.screens[self.current_index]
        if isinstance(widget, NowPlayingWidget):
            print("[CAROUSEL] ⏯ Toggling media play/pause...")
            widget.toggle_playback()
        elif isinstance(widget, SystemMonitorWidget):
            print("[CAROUSEL] 📊 Cycling system telemetry mode...")
        else:
            print(f"[CAROUSEL] Action triggered on {name}")

    def render(self, canvas: RKCanvas):
        """Render the active dashboard widget onto the canvas."""
        _, active_widget = self.screens[self.current_index]
        active_widget.update_and_render(canvas)
        
        # Draw a subtle page indicator dot at the bottom center
        dot_y = PANEL_HEIGHT - 6
        center_x = PANEL_WIDTH // 2
        dot_spacing = 10
        total_w = (len(self.screens) - 1) * dot_spacing
        start_x = center_x - (total_w // 2)
        
        for i in range(len(self.screens)):
            dx = start_x + (i * dot_spacing)
            color = (0, 229, 255) if i == self.current_index else (60, 68, 80)
            radius = 2 if i == self.current_index else 1
            canvas.draw.ellipse([dx - radius, dot_y - radius, dx + radius, dot_y + radius], fill=color)
