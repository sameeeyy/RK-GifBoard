"""
RK-S98 Screen 2: Now Playing Media & Spotify Dashboard
"""
import asyncio
import math
import time
from typing import Optional, Tuple
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as MediaManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus
)
from ..canvas import (
    RKCanvas, CLR_BG, CLR_SURFACE, CLR_BORDER,
    CLR_TEXT_PRI, CLR_TEXT_SEC, CLR_CYAN, CLR_GREEN, CLR_PURPLE
)

class NowPlayingWidget:
    """Renders active Spotify, YouTube, or Windows media info and animated equalizer."""
    
    def __init__(self):
        self.title = "No Media Active"
        self.artist = "Select audio source to play"
        self.is_playing = False
        self.app_name = "MEDIA"
        self.anim_tick = 0
        self.last_query_time = 0
        self.session_mgr = None
        
    async def _update_media_async(self):
        try:
            if not self.session_mgr:
                self.session_mgr = await MediaManager.request_async()
            session = self.session_mgr.get_current_session()
            if session:
                props = await session.try_get_media_properties_async()
                info = session.get_playback_info()
                
                self.title = props.title if props.title else "Unknown Track"
                self.artist = props.artist if props.artist else "Unknown Artist"
                self.is_playing = (info.playback_status == PlaybackStatus.PLAYING)
                
                app_id = session.source_app_user_model_id or ""
                if "spotify" in app_id.lower():
                    self.app_name = "SPOTIFY"
                elif "edge" in app_id.lower():
                    self.app_name = "YOUTUBE / BROWSER"
                elif "chrome" in app_id.lower():
                    self.app_name = "CHROME MEDIA"
                else:
                    self.app_name = "NOW PLAYING"
            else:
                self.title = "No Track Playing"
                self.artist = "Turn knob to change screen"
                self.is_playing = False
                self.app_name = "MEDIA IDLE"
        except Exception:
            pass

    def toggle_playback(self):
        """Send play/pause toggle command on knob press."""
        try:
            async def _toggle():
                if not self.session_mgr:
                    self.session_mgr = await MediaManager.request_async()
                session = self.session_mgr.get_current_session()
                if session:
                    await session.try_toggle_play_pause_async()
            asyncio.run(_toggle())
        except Exception:
            pass

    def update_and_render(self, canvas: RKCanvas):
        # Poll Windows Media API every 0.8 seconds
        now = time.time()
        if now - self.last_query_time > 0.8:
            self.last_query_time = now
            try:
                asyncio.run(self._update_media_async())
            except Exception:
                pass
                
        self.anim_tick += 1
        canvas.clear(CLR_BG)
        
        # 1. Top Navigation / Header Bar
        canvas.draw.text((12, 8), self.app_name, font=canvas.font_small, fill=CLR_GREEN)
        canvas.draw.text((105, 8), "•", font=canvas.font_small, fill=CLR_TEXT_SEC)
        status_text = "PLAYING" if self.is_playing else "PAUSED"
        status_color = CLR_GREEN if self.is_playing else CLR_TEXT_SEC
        canvas.draw.text((115, 8), status_text, font=canvas.font_small, fill=status_color)
        
        canvas.draw.text((220, 8), "KNOB: PLAY/PAUSE", font=canvas.font_small, fill=CLR_TEXT_SEC)
        canvas.draw.line([(12, 24), (308, 24)], fill=CLR_BORDER, width=1)
        
        # 2. Main Media Card
        canvas.draw_card(12, 32, 296, 128)
        
        # Vinyl / Disc Artwork Icon Placeholder
        disc_cx, disc_cy, disc_r = 52, 92, 36
        canvas.draw.ellipse([disc_cx - disc_r, disc_cy - disc_r, disc_cx + disc_r, disc_cy + disc_r], fill=(28, 33, 41), outline=CLR_BORDER, width=2)
        # Inner groove rings
        canvas.draw.ellipse([disc_cx - 24, disc_cy - 24, disc_cx + 24, disc_cy + 24], outline=(45, 52, 64), width=1)
        canvas.draw.ellipse([disc_cx - 12, disc_cy - 12, disc_cx + 12, disc_cy + 12], fill=CLR_GREEN if self.is_playing else CLR_TEXT_SEC)
        
        # Track Info (Right of Disc)
        # Truncate title if too long
        display_title = self.title if len(self.title) < 22 else self.title[:20] + "..."
        display_artist = self.artist if len(self.artist) < 26 else self.artist[:24] + "..."
        
        canvas.draw.text((102, 46), display_title, font=canvas.font_title, fill=CLR_TEXT_PRI)
        canvas.draw.text((102, 70), display_artist, font=canvas.font_body, fill=CLR_CYAN)
        
        # Animated Graphic Equalizer Bars (8 vertical spectrum bars)
        eq_x = 102
        eq_y = 120
        num_bars = 10
        bar_w = 12
        spacing = 4
        
        for b in range(num_bars):
            if self.is_playing:
                # Organic bounce using sine wave harmonics
                h_factor = (math.sin(self.anim_tick * 0.35 + b * 0.8) + 1.0) / 2.0
                bar_h = int(6 + h_factor * 20)
            else:
                bar_h = 4
                
            bx = eq_x + b * (bar_w + spacing)
            by = eq_y - bar_h
            bar_color = CLR_GREEN if b < 6 else (CLR_CYAN if b < 8 else CLR_PURPLE)
            canvas.draw.rounded_rectangle([bx, by, bx + bar_w, eq_y], radius=2, fill=bar_color)
            
        # Status footer inside card
        canvas.draw.line([(102, 134), (294, 134)], fill=CLR_BORDER, width=1)
        canvas.draw.text((102, 140), "ROTARY KNOB CYCLES PAGES", font=canvas.font_small, fill=CLR_TEXT_SEC)
