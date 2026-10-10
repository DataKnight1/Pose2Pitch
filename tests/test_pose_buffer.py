"""Pose buffer (web/js/pose-buffer.js): alignment, short display interpolation and gaps."""

import pytest
from test_pose_viewer import browser, static_url


@pytest.fixture
def page(browser, static_url):
    """Browser page with `PoseBuffer` loaded."""
    page = browser.new_page()
    page.goto(static_url + "/js/pose-buffer.js")
    page.evaluate("async () => { window.PoseBuffer = (await import('/js/pose-buffer.js')).PoseBuffer; }")
    yield page
    page.close()


def test_team_pose_alignment_and_short_interpolation(page):
    result = page.evaluate("""() => {
      const samples = [
        {player_id:1,period:1,timestamp_ms:1000,skeleton:{neck:[0,0,1.5],midHip:[0,0,1]},pose:{pose_confidence:80,avg_error_cm:8,left_knee_deg:120}},
        {player_id:1,period:1,timestamp_ms:1200,skeleton:{neck:[2,0,1.5],midHip:[2,0,1],lWrist:[1,0,1]},pose:{pose_confidence:60,avg_error_cm:15,left_knee_deg:140}},
        {player_id:2,period:1,timestamp_ms:1000,skeleton:{neck:[10,0,1.5]},pose:{pose_confidence:null}},
        {player_id:1,period:2,timestamp_ms:1000,skeleton:{neck:[20,0,1.5]},pose:{pose_confidence:90}}
      ];
      const buffer = new PoseBuffer(samples);
      return {mid:buffer.at(1,1,1100),exact:buffer.at(1,1,1200),other:buffer.at(2,1,1000),
        half:buffer.at(1,2,1000),missing:buffer.at(3,1,1100),input:samples[0].skeleton.neck};
    }""")
    assert result["mid"]["skeleton"]["neck"] == [1, 0, 1.5]
    assert "lWrist" not in result["mid"]["skeleton"]
    assert result["mid"]["pose_status"] == "interpolated"
    assert result["mid"]["pose"]["pose_confidence"] == 60
    assert result["mid"]["pose"]["avg_error_cm"] == 15
    assert result["mid"]["pose"]["left_knee_deg"] == 120
    assert result["exact"]["pose_status"] == "measured"
    assert result["other"]["skeleton"]["neck"][0] == 10
    assert result["half"]["skeleton"]["neck"][0] == 20
    assert result["missing"]["pose_status"] == "missing"
    assert result["input"] == [0, 0, 1.5]


def test_no_long_gap_hold_or_invalid_joint_invention(page):
    result = page.evaluate("""() => {
      const buffer = new PoseBuffer([
        {player_id:1,period:1,timestamp_ms:1000,skeleton:{neck:[0,0,1.5],lHip:[null,0,1]}},
        {player_id:1,period:1,timestamp_ms:2000,skeleton:{neck:[5,0,1.5]}},
      ]);
      return [buffer.at(1,1,1120),buffer.at(1,1,1121),buffer.at(1,1,1500),buffer.at(1,2,1000)];
    }""")
    assert result[0]["pose_status"] == "nearest"
    assert set(result[0]["skeleton"]) == {"neck"}
    assert all(item["pose_status"] == "missing" for item in result[1:])
