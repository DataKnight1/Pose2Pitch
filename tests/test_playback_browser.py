"""Browser-executed playback contracts; no Node runtime required."""

from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def browser_page():
    """Browser page that loads `playback.js` in isolation."""
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page()
        source = (ROOT / "web/js/playback.js").read_text(encoding="utf-8")
        page.route(
            "http://playback.test/**",
            lambda route: route.fulfill(
                body=source if route.request.url.endswith(".js") else "<html></html>",
                content_type="application/javascript" if route.request.url.endswith(".js") else "text/html",
            ),
        )
        page.goto("http://playback.test/")
        page.evaluate("async () => { window.playbackModule = await import('/playback.js'); }")
        yield page
        browser.close()


def test_seek_uses_requested_time_in_last_window(browser_page):
    result = browser_page.evaluate("""async () => {
      const {PlaybackController} = window.playbackModule;
      let displayed;
      const c = new PlaybackController({
        load: async (_, start) => ({frames: Array.from({length:601}, (_,i) => ({timestamp_ms:start+i*100}))}),
        onFrame:f=>displayed=f.timestamp_ms, onStatus:()=>{}, onError:e=>{throw e}
      });
      c.reset(1,0,120000);
      await c.seek(119900);
      return {displayed, time:c.time};
    }""")
    assert result == {"displayed": 119900, "time": 119900}


def test_boundary_loading_is_single_flight_and_pause_holds(browser_page):
    result = browser_page.evaluate("""async () => {
      const {PlaybackController} = window.playbackModule;
      let calls=0, finish;
      const c=new PlaybackController({
        load:()=>{calls++;return new Promise(r=>finish=r)},
        onFrame:()=>{},onStatus:()=>{},onError:e=>{throw e}
      });
      c.reset(1,0,120000); c.frames=[{timestamp_ms:0},{timestamp_ms:100}]; c.playing=true;
      c.advance(200);
      for(let i=0;i<60;i++)c.advance(16);
      const frozen=c.time;
      finish({frames:[{timestamp_ms:200},{timestamp_ms:300},{timestamp_ms:400}]});
      await Promise.resolve(); await Promise.resolve();
      c.toggle(); c.advance(100);
      return {calls,frozen,paused:!c.playing,time:c.time};
    }""")
    assert result == {"calls": 1, "frozen": 200, "paused": True, "time": 200}


def test_stale_seek_and_match_responses_are_ignored(browser_page):
    result = browser_page.evaluate("""async () => {
      const {PlaybackController}=window.playbackModule;
      const pending=[];let displayed;
      const c=new PlaybackController({load:()=>new Promise(r=>pending.push(r)),
        onFrame:f=>displayed=f.timestamp_ms,onStatus:()=>{},onError:e=>{throw e}});
      c.reset(1,0,200000);
      const a=c.seek(10000), b=c.seek(80000);
      pending[1]({frames:[{timestamp_ms:80000}]}); await b;
      pending[0]({frames:[{timestamp_ms:10000}]}); await a;
      const newest=displayed;
      const oldMatch=c.seek(150000);
      c.reset(2,0,200000);
      pending[2]({frames:[{timestamp_ms:150000}]}); await oldMatch;
      return {newest,displayed,frames:c.frames.length,match:c.matchId};
    }""")
    assert result == {"newest": 80000, "displayed": 80000, "frames": 0, "match": 2}


def test_end_of_match_and_request_failure(browser_page):
    result = browser_page.evaluate("""async () => {
      const {PlaybackController}=window.playbackModule; let error;
      const c=new PlaybackController({load:async()=>{throw new Error('offline')},
        onFrame:()=>{},onStatus:()=>{},onError:e=>error=e.message});
      c.reset(1,0,100);c.frames=[{timestamp_ms:0},{timestamp_ms:100}];c.playing=true;
      c.advance(300);const stopped=!c.playing&&c.time===100;
      await c.seek(0,{reload:true});
      return {stopped,error,loading:c.loading,playing:c.playing};
    }""")
    assert result == {"stopped": True, "error": "offline", "loading": False, "playing": False}


def test_backward_seek_reuses_cached_window(browser_page):
    result = browser_page.evaluate("""async () => {
      let calls=0, displayed;
      const c=new playbackModule.PlaybackController({load:async(_,start)=>{calls++;
        return {frames:[{timestamp_ms:start},{timestamp_ms:start+60000}]};},
        onFrame:f=>displayed=f.timestamp_ms,onStatus:()=>{},onError:e=>{throw e}});
      c.reset(1,0,240000);
      await c.seek(1000); await c.seek(130000); await c.seek(1000);
      return {calls,displayed};
    }""")
    assert result == {"calls": 2, "displayed": 0}


def test_pause_during_loading_and_speed(browser_page):
    result = browser_page.evaluate("""async () => {
      let finish;
      const c=new playbackModule.PlaybackController({load:()=>new Promise(r=>finish=r),
        onFrame:()=>{},onStatus:()=>{},onError:e=>{throw e}});
      c.reset(1,0,120000);
      const pending=c.seek(100,{resume:true}); c.toggle();
      finish({frames:[{timestamp_ms:0},{timestamp_ms:1000}]}); await pending;
      const paused=!c.playing;
      c.speed=2; c.toggle(); c.advance(100);
      return {paused,time:c.time};
    }""")
    assert result == {"paused": True, "time": 300}


def test_pose_clock_is_not_limited_to_tracking_frames(browser_page):
    result = browser_page.evaluate("""async () => {
      const displayed=[],requests=[];
      const c=new playbackModule.PlaybackController({
        windowMs:15000,cacheSize:2,
        load:async(_,start,duration)=>{
          requests.push([start,duration]);
          return {frames:Array.from({length:151},(_,i)=>({timestamp_ms:start+i*100}))};
        },
        onFrame:(frame,time)=>displayed.push([frame.timestamp_ms,time]),
        onStatus:()=>{},onError:e=>{throw e}
      });
      c.reset(1,0,120000);
      await c.seek(0,{resume:true});
      c.advance(40);c.advance(40);c.advance(40);
      await c.seek(16000);await c.seek(31000);await c.seek(46000);
      return {displayed:displayed.slice(0,4),requests,cache:c.cache.size};
    }""")
    assert result["displayed"] == [[0, 0], [0, 40], [0, 80], [100, 120]]
    assert result["requests"] == [[0, 15000], [15000, 15000], [30000, 15000], [45000, 15000]]
    assert result["cache"] == 2
