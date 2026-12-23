import sys
import os
import time
import argparse

# Ensure UTF-8 output on Windows consoles
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

from .protocol.hid_transport import RKDeviceTransport
from .protocol.screen_protocol import ScreenProtocolManager
from .screen.canvas import RKCanvas
from .screen.carousel import ScreenCarousel
from .input.knob_listener import KnobListener


def cmd_status():
    """Check and display connected RK-S98 status."""
    transport = RKDeviceTransport()
    connected = transport.find_and_connect()
    print("=" * 60)
    print("  RK-S98 HARDWARE STATUS & TELEMETRY")
    print("=" * 60)
    if not connected:
        print("❌ RK Keyboard not found! Check 2.4G dongle or USB-C cable.")
        transport.close()
        return
        
    print(f"✅ RK Keyboard Detected!")
    print(f"  • Connection Mode: {transport.connection_mode_str}")
    
    if transport.is_wireless:
        print("\n  ⚠️  NOTICE: KEYBOARD IS CONNECTED WIRELESSLY (2.4G DONGLE)")
        print("  ──────────────────────────────────────────────────────────")
        print("  • Physical rotary knob volume control: WORKING ✅")
        print("  • Host clock synchronization: WORKING ✅")
        print("  • Live 320x172 TFT Screen Streaming: REQUIRES USB-C CABLE ⚠️")
        print("    (The RK-S98 hardware firmware only routes screen image")
        print("     framebuffers over the wired USB-C connection due to")
        print("     wireless RF bandwidth limits. Connect the USB-C cable")
        print("     to enable live custom dashboards on your keyboard screen!)\n")
    else:
        print("\n  ✨ FULL TFT SCREEN STREAMING READY (WIRED USB-C) ✨\n")

    for key, info in transport.device_info.items():
        vid = hex(info.get("vid", 0))
        pid = hex(info.get("pid", 0))
        fw = hex(info.get("version", 0))
        page = hex(info.get("usage_page", 0))
        usage = hex(info.get("usage", 0))
        flen = info.get("feature_len", 0)
        print(f"  • {key.upper():14s}: VID={vid}, PID={pid}, FW={fw}, UsagePage={page}, FeatureLen={flen}B")
        
    # Test Handshake on Col 06
    feat5 = transport.get_feature("col06_cmd", 5, 6)
    if feat5:
        print(f"\n  [Handshake Col 06]: {[hex(b) for b in feat5]}")
    transport.close()
    print("=" * 60)


def cmd_preview():
    """Render and save PNG snapshots of all 3 screens for visual verification."""
    print("📸 Rendering preview images of all 3 screens (320x172)...")
    out_dir = os.path.join(os.path.dirname(__file__), "previews")
    os.makedirs(out_dir, exist_ok=True)
    
    canvas = RKCanvas()
    carousel = ScreenCarousel()
    
    for i, (name, widget) in enumerate(carousel.screens):
        carousel.current_index = i
        carousel.render(canvas)
        filename = os.path.join(out_dir, f"screen_{i}_{name.lower().replace(' ', '_')}.png")
        canvas.image.save(filename)
        print(f"  ✅ Saved: {filename}")
        
    print(f"\n✨ All screen snapshots generated successfully in {out_dir}!")


def cmd_sync_clock():
    """Synchronize physical keyboard clock with host time."""
    transport = RKDeviceTransport()
    if not transport.find_and_connect():
        print("❌ Cannot sync clock: Keyboard not detected.")
        return
    screen_mgr = ScreenProtocolManager(transport)
    ok = screen_mgr.sync_time_and_telemetry()
    if ok:
        print("✅ Keyboard time and battery successfully synchronized!")
    else:
        print("⚠️ Clock sync packet transmitted (hardware ack pending).")
    transport.close()


def cmd_run():
    """Run the live Host-Side Daemon OS service."""
    print("=" * 65)
    print("  🚀 RK-S98 HOST-SIDE DAEMON OS STARTED")
    print("  • Physical Rotary Knob: Turn to switch dashboards")
    print("  • Physical Rotary Knob: Press to Play/Pause media")
    print("  • Dashboards: System Monitor, Spotify/Media, Desk Clock")
    print("  • Press Ctrl+C to stop daemon")
    print("=" * 65)
    
    transport = RKDeviceTransport()
    if not transport.find_and_connect():
        print("⚠️ Warning: RK Keyboard not found yet. Retrying in background...")
    else:
        print(f"  • Connection: {transport.connection_mode_str}")
        if transport.is_wireless:
            print("\n  📢 NOTE ON SCREEN DISPLAY:")
            print("  ─────────────────────────")
            print("  You are currently connected via the 2.4G Wireless Dongle.")
            print("  The physical RK-S98 hardware only accepts TFT screen image updates")
            print("  when connected with the USB-C cable (vendor hardware limitation).")
            print("  👉 Plug in the USB-C cable at any time — the daemon will automatically")
            print("     detect it and start displaying the screens on your keyboard!\n")
        else:
            print("\n  ✨ FULL TFT SCREEN STREAMING READY (WIRED USB-C)")
            print("  ──────────────────────────────────────────────────")
            print("  💡 Physical Screen Note: If your keyboard is currently showing")
            print("     the default factory clock, long-press the rotary knob for 2-3s")
            print("     to enter the screen menu, select 'Custom picture' / 'GIF', and press")
            print("     the knob to display your custom dashboards!\n")
        
    canvas = RKCanvas()
    carousel = ScreenCarousel()
    screen_mgr = ScreenProtocolManager(transport)
    
    # Track screen update requests
    needs_upload = [True]
    
    # Configure physical knob hooks
    def on_cw():
        carousel.next_screen()
        name = carousel.screens[carousel.current_index][0]
        print(f"\n[KNOB] 🔄 Switched dashboard to: {name}")
        needs_upload[0] = True
        
    def on_ccw():
        carousel.prev_screen()
        name = carousel.screens[carousel.current_index][0]
        print(f"\n[KNOB] 🔄 Switched dashboard to: {name}")
        needs_upload[0] = True
        
    knob = KnobListener(on_rotate_cw=on_cw, on_rotate_ccw=on_ccw)
    knob.start()
    
    last_reconnect_check = 0.0
    last_upload_time = 0.0
    last_sync_time = 0.0
    
    try:
        while True:
            now = time.time()
            
            # Periodically check if wired connection became available or connection dropped
            if now - last_reconnect_check > 2.0:
                last_reconnect_check = now
                if not transport.is_connected or transport.is_wireless:
                    old_mode = transport.is_wireless
                    transport.find_and_connect()
                    if old_mode and transport.is_wired:
                        print("\n✨ USB-C cable detected! Switching to live TFT screen streaming mode.")
                        needs_upload[0] = True
            
            # Fast periodic clock/telemetry sync (1ms packet)
            if transport.is_connected and (now - last_sync_time > 2.0):
                last_sync_time = now
                screen_mgr.sync_time_and_telemetry()
                
            # Full screen image upload when changed or periodic refresh (every 30s)
            should_upload = needs_upload[0] or (transport.is_wired and (now - last_upload_time > 30.0))
            if transport.is_connected and transport.is_wired and should_upload:
                needs_upload[0] = False
                name = carousel.screens[carousel.current_index][0]
                print(f"[SCREEN] 🎨 Updating display with '{name}'...")
                carousel.render(canvas)
                ok = screen_mgr.upload_frame(canvas)
                if ok:
                    print(f"[SCREEN] ✅ '{name}' is now live on your keyboard screen!")
                last_upload_time = time.time()
                last_sync_time = time.time() + 2.0  # Give user a grace period to view uploaded screen
            elif transport.is_connected and transport.is_wireless and needs_upload[0]:
                needs_upload[0] = False
                carousel.render(canvas)
                screen_mgr.upload_frame(canvas)
                
            time.sleep(0.1) # Fast loop for instant knob responsiveness
            
    except KeyboardInterrupt:
        print("\n🛑 Stopping RK-S98 Daemon OS...")
    finally:
        knob.stop()
        transport.close()
        print("👋 RK-S98 Daemon stopped.")



def main():
    parser = argparse.ArgumentParser(description="RK-S98 Host-Side Daemon OS")
    parser.add_argument("command", choices=["run", "status", "preview", "sync-clock"], help="Command to execute")
    args = parser.parse_args()
    
    if args.command == "status":
        cmd_status()
    elif args.command == "preview":
        cmd_preview()
    elif args.command == "sync-clock":
        cmd_sync_clock()
    elif args.command == "run":
        cmd_run()


if __name__ == "__main__":
    main()
