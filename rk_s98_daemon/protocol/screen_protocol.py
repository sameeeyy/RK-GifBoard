"""
RK-S98 Screen Protocol Manager - Frame Transmission & Clock Synchronization
"""
import datetime
import psutil
import time
from typing import Optional
from .hid_transport import RKDeviceTransport
from .framing import (
    build_page_packet, build_screen_param_packet,
    build_gif_param_packet, RK_AUTH_PASSWORD
)
from ..screen.canvas import RKCanvas

class ScreenProtocolManager:
    """Manages clock sync and frame transmission to the 320x172 screen."""
    
    def __init__(self, transport: RKDeviceTransport):
        self.transport = transport
        self.handshake_done = False
        self._wireless_warning_logged = False
        self.is_uploading = False
        
    def sync_time_and_telemetry(self) -> bool:
        """Synchronize the physical keyboard's internal clock and battery with host OS."""
        if self.is_uploading:
            # Do not interrupt an active frame streaming session
            return False
            
        if not self.transport.is_connected or "col01_screen" not in self.transport.handles:
            return False
            
        now = datetime.datetime.now()
        battery = psutil.sensors_battery()
        bat_val = int(battery.percent) if battery else 100
        
        pkt = build_screen_param_packet(
            report_id=9,
            dt=now,
            battery=bat_val,
            target_len=520
        )
        
        ok = self.transport.set_feature("col01_screen", pkt)
        return ok

    def ensure_screen_handshake(self) -> bool:
        """Perform CDevG5KB screen device handshake (0x82) on col01_screen."""
        if self.handshake_done:
            return True
        h = self.transport.handles.get("col01_screen")
        if not h:
            return False
            
        buf = bytearray(520)
        buf[0] = 9      # Report ID = 9 for screen endpoint
        buf[1] = 0x82   # Handshake opcode
        buf[2] = 1
        buf[3] = 0
        buf[4] = 1
        buf[6] = 6
        ok = self.transport.set_feature("col01_screen", bytes(buf))
        if ok:
            time.sleep(0.05)
            resp = self.transport.get_feature("col01_screen", 9, 520)
            if resp and len(resp) >= 8 and resp[1] in (0x82, 0x0A):
                self.handshake_done = True
                return True
        return False

    def upload_frame(self, canvas: RKCanvas) -> bool:
        """
        Encodes the current 320x172 canvas into big-endian RGB565 and streams
        chunks to the keyboard display via HID Feature Reports on col01_screen,
        with lockstep HID Input Report ACK draining on each chunk to prevent
        the keyboard MCU's USB TX FIFO from stalling.
        """
        if not self.transport.is_connected:
            return False
            
        # The physical RK-S98 hardware only routes screen framebuffer over USB-C wired mode
        if self.transport.is_wireless:
            if not self._wireless_warning_logged:
                print("\n[DISPLAY] ℹ️ Keyboard is on 2.4G Wireless Dongle.")
                print("          Live screen rendering requires the USB-C cable.")
                print("          Please plug in the USB-C cable to see the dashboards on your screen!\n")
                self._wireless_warning_logged = True
            return False
            
        # Ensure col01_screen is present
        if "col01_screen" not in self.transport.handles:
            return False
            
        self.is_uploading = True
        try:
            # 1. Hardware screen handshake
            self.ensure_screen_handshake()
            
            # 2. SetGIFParam Mode 1 (Init upload: frame_num=1, delay=0, mode=1)
            pkt_init = build_gif_param_packet(
                report_id=9,
                gif_index=0,
                frame_num=1,
                gif_delay_ms=0,
                mode=1,
                target_len=520
            )
            self.transport.set_feature("col01_screen", pkt_init)
            time.sleep(0.12) # 120ms sleep matching DeviceDriver.exe (0x0046668F)
            self.transport.get_feature("col01_screen", 9, 520)
            
            # 3. Stream all 215 chunks to col01_screen with per-chunk ACK synchronization
            chunks = canvas.to_chunks(chunk_size=512)
            total_chunks = len(chunks)
            for i, chunk in enumerate(chunks):
                pkt = build_page_packet(
                    report_id=9,
                    cmd_type=0x0C,
                    sub_cmd=0x00,
                    frame_index=0,
                    seq_index=i,
                    payload=chunk,
                    target_len=520,
                    use_crc=False  # ScreenCRC is 0 for RK-S98 (PID 0x0241)
                )
                ok = self.transport.set_feature("col01_screen", pkt)
                if not ok:
                    return False
                
                # CRITICAL: Read the 8-byte Input Report ACK emitted by MCU for chunk i.
                # If unread, MCU's USB TX FIFO remains full, stalling the firmware at "loading 00%".
                self.transport.read_input_report("col01_screen", 8)
                
            # 4. SetGIFParam Mode 2 (Commit & Display on hardware TFT screen)
            time.sleep(0.05) # 50ms sleep matching DeviceDriver.exe (0x00466730)
            pkt_commit = build_gif_param_packet(
                report_id=9,
                gif_index=0,
                frame_num=1,
                gif_delay_ms=180,
                mode=2,
                target_len=520
            )
            ok_commit = self.transport.set_feature("col01_screen", pkt_commit)
            time.sleep(0.50) # 500ms post-commit delay matching DeviceDriver.exe (0x00466775)
            self.transport.get_feature("col01_screen", 9, 520)
            return ok_commit
        finally:
            self.is_uploading = False
