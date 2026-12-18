"""Every 2D pitch view draws +x right and +y up, so a player is on the same side in each view (docs/user-guide.md)."""

import pytest

from test_pose_viewer import browser, static_url  # noqa: F401

PAGE = """
<style>body{margin:0}canvas{display:block;width:400px;height:260px}</style>
<canvas id="a"></canvas><canvas id="b"></canvas><canvas id="c"></canvas><canvas id="d"></canvas>
"""

CHECK = """async () => {
  const {PitchRenderer, drawSpaceProxy} = await import('/js/pitch.js');
  const {projection, renderAnalysis} = await import('/js/analysis.js');
  const {StudioPitch} = await import('/js/studio-pitch.js');
  const {drawPreview} = await import('/js/insights.js');
  const W = 400, H = 260;
  // A magenta player at y = +10 m and a cyan player at y = -10 m, both at x = 0.
  const meta = {
    pitch_length: 105, pitch_width: 68,
    teams: [{team_id: 1, jersey_color: '#ff00ff'}, {team_id: 2, jersey_color: '#00ffff'}],
    players: [{player_id: 7, team_id: 1}, {player_id: 8, team_id: 2}],
  };
  const frame = {players: [{player_id: 7, x: 0, y: 10}, {player_id: 8, x: 0, y: -10}]};
  /** Mean row of the pixels close to an exact colour, or null when none is drawn. */
  const meanRow = (canvas, [r, g, b]) => {
    const {data, width} = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height);
    let sum = 0, n = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (Math.abs(data[i] - r) < 40 && Math.abs(data[i + 1] - g) < 40 && Math.abs(data[i + 2] - b) < 40) {
        sum += Math.floor(i / 4 / width); n += 1;
      }
    }
    return n ? sum / n : null;
  };
  /** True when the +y (magenta) player is drawn above the -y (cyan) player. */
  const upAbove = canvas => {
    const up = meanRow(canvas, [255, 0, 255]), down = meanRow(canvas, [0, 255, 255]);
    return up != null && down != null && up < down;
  };
  const $ = id => document.getElementById(id);
  const lab = y => PitchRenderer.prototype.transform.call({meta}, 0, y, W, H).y;
  const studio = StudioPitch.prototype.layout.call({canvas: $('a'), view: {x0: -52.5, x1: 52.5, y0: -34, y1: 34}}).p;
  const analysis = projection(W, H).p;
  drawSpaceProxy($('b'), frame, meta);
  renderAnalysis($('c'), 'reach', null, {meta, frame, playerId: null});
  drawPreview($('d'), {
    pitch: {length_m: 105, width_m: 68}, defender_id: 7, carrier_id: 8, ball: null,
    players: [[0, 10, '#ff00ff', true, 7], [0, -10, '#00ffff', true, 8]],
  });
  return {
    lab_transform: lab(10) < lab(-10),
    studio_layout: studio(0, 10)[1] < studio(0, -10)[1],
    analysis_projection: analysis(0, 10)[1] < analysis(0, -10)[1],
    space_proxy_pixels: upAbove($('b')),
    analysis_pixels: upAbove($('c')),
    insights_preview_pixels: upAbove($('d')),
  };
}"""


@pytest.fixture
def axes_page(browser, static_url):  # noqa: F811
    """A page on the static server with four sized canvases."""
    page = browser.new_page(viewport={"width": 900, "height": 1200}, device_scale_factor=1)
    page.route("**/axes-test", lambda route: route.fulfill(content_type="text/html", body=PAGE))
    page.goto(static_url + "/axes-test")
    yield page
    page.close()


def test_every_2d_pitch_view_draws_positive_y_upwards(axes_page):
    result = axes_page.evaluate(CHECK)
    assert result == dict.fromkeys(result, True), result
    assert len(result) == 6
