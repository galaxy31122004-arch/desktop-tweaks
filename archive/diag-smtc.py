import asyncio
import threading
from datetime import datetime, timezone
from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as SM

loop = asyncio.new_event_loop()
threading.Thread(target=lambda: (asyncio.set_event_loop(loop), loop.run_forever()), daemon=True).start()


async def main():
    mgr = await SM.request_async()
    cur = mgr.get_current_session()
    print("current:", cur.source_app_user_model_id if cur else None, flush=True)
    sessions = list(mgr.get_sessions())
    print("sessions:", len(sessions), flush=True)
    for s in sessions:
        info = s.get_playback_info()
        c = info.controls
        tl = s.get_timeline_properties()
        props = await s.try_get_media_properties_async()
        print("---", s.source_app_user_model_id, "|", props.title, "|", props.artist, flush=True)
        print(" status:", int(info.playback_status), flush=True)
        print(" enabled: toggle=%s play=%s pause=%s next=%s prev=%s seek=%s" % (
            c.is_play_pause_toggle_enabled, c.is_play_enabled, c.is_pause_enabled,
            c.is_next_enabled, c.is_previous_enabled, c.is_playback_position_enabled), flush=True)
        print(" pos:", tl.position, "end:", tl.end_time, "updated:", tl.last_updated_time, flush=True)

try:
    asyncio.run_coroutine_threadsafe(main(), loop).result(timeout=15)
except Exception as e:
    print("ERROR/timeout:", repr(e), flush=True)
import os
os._exit(0)
