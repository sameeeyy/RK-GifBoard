"""
RK-S98 Protocol Driver - Framing & Checksum Implementation
Accurately reverse-engineered from vendor CDevG5KB driver (DeviceDriver.exe).
"""
import datetime
from typing import List, Tuple, Optional

# Authentication password observed in Dev/0241/KB.ini: Psd=6,0,0,0,0,79
RK_AUTH_PASSWORD = bytes([6, 0, 0, 0, 0, 0x79])

def compute_rk_checksum(payload: bytes) -> int:
    """
    Reverse-engineered checksum algorithm from CDevG5KB::WriteBitmap / AccessData.
    Interleaves even and odd byte summations and subtracts from 0xFF.
    Computed strictly across the data payload.
    """
    cl = 0
    dl = 0
    n = len(payload)
    for i in range(0, n - 1, 2):
        cl = (cl + payload[i]) & 0xFF
        dl = (dl + payload[i + 1]) & 0xFF
    extra = payload[-1] if (n % 2 != 0) else 0
    return (0xFF - cl - dl - extra) & 0xFF


def build_page_packet(
    report_id: int,
    cmd_type: int = 0x0C,
    sub_cmd: int = 0x00,
    frame_index: int = 0,
    seq_index: int = 0,
    payload: bytes = b"",
    target_len: int = 520,
    use_crc: bool = False
) -> bytes:
    """
    Constructs an 8-byte framed chunk packet for CDevG5KB screen frame transmission.
    Reverse-engineered header layout from CDevG5KB::WriteBitmap (0x00412B20):
      [0]: Report ID (0x09 on col01_screen)
      [1]: Command Type (0x0C: Write Screen Frame Memory)
      [2]: Sub-command (0x00)
      [3]: Frame Index (0: active screen buffer)
      [4]: Sequence Index (0, 1, 2, ... chunk sequence)
      [5]: Checksum (0 when ScreenCRC=0 in KB.ini, else compute_rk_checksum)
      [6]: Payload Length Low Byte (e.g. 512 & 0xFF = 0x00)
      [7]: Payload Length High Byte (e.g. 512 >> 8 = 0x02)
      [8..]: Data Payload (RGB565 chunk, padded up to target_len)
    """
    payload_len = len(payload)
    chunk = bytearray(max(target_len, 8 + payload_len))
    chunk[0] = report_id
    chunk[1] = cmd_type
    chunk[2] = sub_cmd
    chunk[3] = frame_index & 0xFF
    chunk[4] = seq_index & 0xFF
    chunk[5] = compute_rk_checksum(payload) if use_crc else 0
    chunk[6] = payload_len & 0xFF
    chunk[7] = (payload_len >> 8) & 0xFF
    
    # Copy payload starting at offset 8
    chunk[8:8 + payload_len] = payload
    return bytes(chunk)


def build_gif_param_packet(
    report_id: int = 9,
    gif_index: int = 0,
    frame_num: int = 1,
    gif_delay_ms: int = 180,
    mode: int = 1,
    target_len: int = 520
) -> bytes:
    """
    Constructs a SetGIFParam packet to configure the TFT screen mode (Opcode 0x0D).
    From CDevG5KB::SetGIFParam (0x004128A0) & CDevG5KB::AccessData (0x0040F700):
      ReportID = 9 (col01_screen, 520 bytes)
      Header:
        [0]: report_id (9)
        [1]: 0x0D (SetGIFParam opcode)
        [2]: 0x05 (subcmd)
        [3]: 0x00
        [4]: 0x01 (AccessData arg3 = 1)
        [5]: 0x05 (AccessData buf[5] = subcmd = 5)
        [6]: 25 (length low = 0x19)
        [7]: 0 (length high)
      Payload (25 bytes at offset 8):
        [8]: ((mode & 0x03) << 6) | (gif_index & 0x3F)
        [9]: frame_num & 0xFF
        [10]: (frame_num >> 8) & 0xFF
        [11]: gif_delay_ms & 0xFF
        [12]: (gif_delay_ms >> 8) & 0xFF
        [13..32]: 0
    """
    payload = bytearray(25)
    payload[0] = ((mode & 0x03) << 6) | (gif_index & 0x3F)
    payload[1] = frame_num & 0xFF
    payload[2] = (frame_num >> 8) & 0xFF
    payload[3] = gif_delay_ms & 0xFF
    payload[4] = (gif_delay_ms >> 8) & 0xFF
    
    pkt = bytearray(target_len)
    pkt[0] = report_id
    pkt[1] = 0x0D  # SetGIFParam opcode
    pkt[2] = 0x05  # subcmd
    pkt[3] = 0x00
    pkt[4] = 0x01  # arg3 in AccessData is 1
    pkt[5] = 0x05  # buf[5] is subcmd (5)
    pkt[6] = 25    # length low (0x19)
    pkt[7] = 0
    pkt[8:8 + 25] = payload
    return bytes(pkt)


def build_screen_param_packet(
    report_id: int = 9,
    dt: Optional[datetime.datetime] = None,
    battery: int = 100,
    target_len: int = 520
) -> bytes:
    """
    Constructs a SetScreenParam packet (Opcode 0x0B) for host clock & telemetry sync.
    From CDevG5KB::SetScreenParam (0x00410230) & ServiceThread_G5_Screen (0x004566E0):
      ReportID = 9 (col01_screen, 520 bytes)
      Header:
        [0]: report_id (9)
        [1]: 0x0B (SetScreenParam opcode)
        [2]: 0x00 (subcmd)
        [3..5]: 0
        [6]: 14 (length)
        [7]: 0
      Payload (14 bytes at offset 8):
        [8]: 0
        [9]: battery percent (0-100)
        [10]: 0
        [11]: year & 0xFF
        [12]: (year >> 8) & 0xFF
        [13]: month (1-12)
        [14]: day (1-31)
        [15]: hour (0-23)
        [16]: minute (0-59)
        [17]: second (0-59)
        [18]: day_of_week (1-7, Mon=1)
        [19..21]: 0
    """
    if dt is None:
        dt = datetime.datetime.now()
        
    payload = bytearray(14)
    payload[0] = 0
    payload[1] = max(0, min(100, battery)) & 0xFF
    payload[2] = 0
    payload[3] = dt.year & 0xFF
    payload[4] = (dt.year >> 8) & 0xFF
    payload[5] = dt.month & 0xFF
    payload[6] = dt.day & 0xFF
    payload[7] = dt.hour & 0xFF
    payload[8] = dt.minute & 0xFF
    payload[9] = dt.second & 0xFF
    payload[10] = (dt.weekday() + 1) & 0xFF
    
    pkt = bytearray(target_len)
    pkt[0] = report_id
    pkt[1] = 0x0B  # SetScreenParam opcode
    pkt[2] = 0x00
    pkt[3] = 0x00
    pkt[4] = 0x00
    pkt[5] = 0x00
    pkt[6] = 14    # length low
    pkt[7] = 0
    pkt[8:8 + 14] = payload
    return bytes(pkt)

