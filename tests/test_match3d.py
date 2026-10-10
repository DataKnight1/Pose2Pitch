"""Geometry and interaction checks use artificial coordinates, not match assets."""

import pytest

from test_pose_viewer import browser, static_url
from test_pose_viewer import JOINTS


@pytest.fixture
def page(browser, static_url):
    """Browser page with an isolated DOM that loads the 3D match renderer."""
    page = browser.new_page(viewport={"width": 1200, "height": 800})
    page.route(
        "**/match-test",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""
      <style>body{margin:0}canvas{display:block;width:100%;height:520px}</style>
      <canvas id="pitch"></canvas>""",
        ),
    )
    page.goto(static_url + "/match-test")
    page.evaluate("""async () => {
      const {Match3D} = await import('/js/match3d.js');
      window.canvas = document.querySelector('canvas');
      window.scene = new Match3D(canvas, id => window.picked = id);
      window.data = {meta:{pitch_length:105,pitch_width:68,
        players:[{player_id:1,team_id:1,number:4,first_name:'Test',last_name:'Player'},
                 {player_id:2,team_id:2,number:7}],
        teams:[{team_id:1,jersey_color:'#ff9900'},{team_id:2,jersey_color:'#eeeeee'}]},
        frame:{timestamp_ms:1000,players:[{player_id:1,x:0,y:0,is_detected:true},
          {player_id:2,x:20,y:-15,is_detected:false}],ball:{x:4,y:3,z:1}},
        selectedId:1,view:'3d'};
      scene.update(data);
    }""")
    yield page
    page.evaluate("scene.dispose()")
    page.close()


def test_camera_motion_picking_and_mobile_framing(page, tmp_path):
    assert page.locator("canvas").get_attribute("data-match-renderer") == "three"
    before = page.evaluate("canvas.toDataURL()")
    page.mouse.move(600, 260)
    page.mouse.down()
    page.mouse.move(670, 290, steps=8)
    page.mouse.up()
    orbit = page.evaluate("canvas.toDataURL()")
    assert orbit != before
    page.evaluate("scene.update(data)")
    assert page.evaluate("canvas.toDataURL()") == orbit
    page.mouse.wheel(0, -200)
    page.wait_for_timeout(100)
    assert page.evaluate("canvas.toDataURL()") != orbit
    page.evaluate("scene.resetCamera('broadcast')")
    assert page.evaluate("canvas.toDataURL()") == before
    point = page.evaluate("scene.lastScreenPlayers.find(p => p.playerId === 2)")
    page.mouse.click(point["x"], point["y"])
    assert page.evaluate("picked") == 2
    page.evaluate("data.frame.players[1].x -= 10; scene.update(data)")
    assert page.evaluate("canvas.toDataURL()") != before
    for width in [1440, 768, 375]:
        page.set_viewport_size({"width": width, "height": 850})
        page.wait_for_timeout(100)
        page.evaluate("scene.resetCamera('broadcast')")
        assert page.evaluate("""() => {
          const L=scene.length/2,W=scene.pitchWidth/2;
          return [[-L,-W],[L,-W],[-L,W],[L,W]].every(([x,z]) =>
            scene.project(scene.ball.position.clone().set(x,0,z)) !== null);
        }"""), "All four pitch corners must fit"
        assert page.evaluate("""() => {
          const {data}=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height);
          let green=0;for(let i=0;i<data.length;i+=4)if(data[i+1]>75 && data[i+1]>data[i]*1.3)green++;
          return green>10000;
        }""")
        page.locator("canvas").screenshot(path=str(tmp_path / f"match-{width}.png"))


def test_missing_pose_stale_snapshot_and_ambiguous_pov(page):
    assert page.evaluate("scene.poseCount") == 0
    page.evaluate("""data.snapshot = {player_id:1,timestamp_ms:1000,
      skeleton:{neck:[0,0,1.5],midHip:[0,0,1],lKnee:[null,0,.5]},
      pose:{pose_confidence:30}, facing:{facing_deg:45,is_ambiguous:true}};
      scene.update(data);""")
    assert page.evaluate("scene.players.get(1).body.boneCount") == 1
    assert page.evaluate("scene.players.get(1).body.material.color.getHexString()") == "f3bd72"
    page.evaluate("data.view='pov';scene.update(data)")
    assert "unresolved" in page.locator("canvas").get_attribute("aria-label")
    page.evaluate("""data.snapshot.facing={facing_deg:45,is_ambiguous:false,
      orientation_confidence:80,resolution_method:'velocity'};scene.update(data)""")
    assert "80%" in page.locator("canvas").get_attribute("aria-label")
    page.evaluate("data.frame.timestamp_ms=1600;scene.update(data)")
    assert page.evaluate("scene.poseCount") == 0
    assert "unresolved" in page.locator("canvas").get_attribute("aria-label")


def test_all_player_bodies_survive_selection_seek_and_missing_snapshots(page, tmp_path):
    page.evaluate(
        """async joints => {
      const {PoseBuffer} = await import('/js/pose-buffer.js');
      data.frame.players = [];const samples=[];
      for(let i=1;i<=22;i++) {
        const x=(i%6)*12-30,y=Math.floor(i/6)*12-20;
        data.frame.players.push({player_id:i,x,y,is_detected:true});
        for(const t of [1000,1200]) samples.push({player_id:i,period:1,timestamp_ms:t,
          skeleton:Object.fromEntries(Object.entries(joints).map(([name,p])=>[name,[p[0]+x+(t-1000)/200,p[1]+y,p[2]]])),
          pose:{pose_confidence:80,avg_error_cm:8}});
      }
      data.frame.period=1;data.frame.poseBuffer=new PoseBuffer(samples);data.snapshot=null;
      scene.update(data);
    }""",
        JOINTS,
    )
    assert page.evaluate("scene.poseCount") == 22
    before = page.evaluate("canvas.toDataURL()")
    page.evaluate("data.frame.pose_timestamp_ms=1040;scene.update(data)")
    assert page.evaluate("canvas.toDataURL()") != before
    assert page.evaluate("data.frame.timestamp_ms") == 1000
    page.evaluate("delete data.frame.pose_timestamp_ms;data.frame.timestamp_ms=1100;scene.update(data)")
    assert page.evaluate("scene.poseCount") == 22
    assert page.evaluate("scene.interpolatedCount") == 22
    label = page.locator("canvas").get_attribute("aria-label")
    assert "0 bodies from measured pose, 22 blended between measured samples" in label  # never called measured
    assert page.evaluate("canvas.toDataURL()") != before
    page.evaluate("data.selectedId=2;data.snapshot={skeleton:null,pose:null};scene.update(data)")
    assert page.evaluate("scene.poseCount") == 22
    assert page.evaluate("[...scene.players.values()].filter(p=>p.group.visible&&p.marker.visible).length") == 0
    for width in [1440, 375]:
        page.set_viewport_size({"width": width, "height": 850})
        page.wait_for_timeout(100)
        assert page.evaluate("scene.poseCount") == 22
        page.locator("canvas").screenshot(path=str(tmp_path / f"team-bodies-{width}.png"))
    page.evaluate("data.frame.timestamp_ms=1600;scene.update(data)")
    assert page.evaluate("scene.poseCount") == 0
    assert page.evaluate("[...scene.players.values()].filter(p=>p.group.visible&&p.marker.visible).length") == 22
    page.evaluate("data.frame.timestamp_ms=1000;scene.update(data)")
    assert page.evaluate("scene.poseCount") == 22
    label = page.locator("canvas").get_attribute("aria-label")
    assert "22 bodies from measured pose, 0 tracking-only players" in label and "blended" not in label
