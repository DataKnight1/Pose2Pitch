"""Pure UI behaviour tested in Chromium without Node or presentation assets."""

from test_pose_viewer import browser, static_url  # noqa: F401


def test_workspace_search_time_and_review(browser, static_url):
    page = browser.new_page()
    page.route("**/workspace-test", lambda route: route.fulfill(body="<main></main>", content_type="text/html"))
    page.goto(static_url + "/workspace-test")
    result = page.evaluate("""async () => {
        const {matchesPlayer, parseMatchTime, reviewPlayers, escapeHtml} = await import('/js/workspace.js');
        const players = [
            {player_id:1, team_id:2, first_name:'Jose', last_name:'Silva', number:8, distance_m:null},
            {player_id:2, team_id:2, first_name:'Andre', last_name:'Costa', number:4, distance_m:100},
            {player_id:3, team_id:3, first_name:'Leo', last_name:'Costa', number:9, distance_m:0},
        ];
        return {
            search: matchesPlayer({...players[0], first_name:'Jos\u00e9'}, 'JOSE 8'),
            miss: matchesPlayer(players[0], 'Costa'),
            times:['00:00','50:12','99:59','12:60','-1:00','3','100:01'].map(t=>parseMatchTime(t,6000000)),
            order: reviewPlayers(players).map(p=>p.player_id),
            filtered:reviewPlayers(players,{team:'2',query:'costa'}).map(p=>p.player_id),
            alpha:reviewPlayers(players,{sort:'name'}).map(p=>p.player_id),
            unchanged:players.map(p=>p.player_id),
            html:escapeHtml('<img src="x">&'),
        };
    }""")
    assert result["search"] and not result["miss"]
    assert result["times"] == [0, 3012000, 5999000, None, None, None, None]
    assert result["order"] == [2, 3, 1]
    assert result["filtered"] == [2]
    assert result["alpha"] == [2, 1, 3]
    assert result["unchanged"] == [1, 2, 3]
    assert result["html"] == "&lt;img src=&quot;x&quot;&gt;&amp;"
    page.close()


def test_period_aware_seek_and_clock_helpers(browser, static_url):
    """docs/architecture.md: 45:30 exists in both halves of 1925299 (real period bounds)."""
    page = browser.new_page()
    page.route("**/workspace-test", lambda route: route.fulfill(body="<main></main>", content_type="text/html"))
    page.goto(static_url + "/workspace-test")
    result = page.evaluate("""async () => {
        const {parseSeekTime, clockToMatch, matchToClock, periodLabel} = await import('/js/workspace.js');
        const periods = [
          {period:1, start_timestamp_ms:0, end_timestamp_ms:3023000,
              clock_offset_ms:0, clock_start_ms:0, clock_end_ms:3023000},
          {period:2, start_timestamp_ms:2700000, end_timestamp_ms:5805000,
              clock_offset_ms:323200, clock_start_ms:3023200, clock_end_ms:6128200},
        ];
        return {
          plain: parseSeekTime('45:30', periods), second: parseSeekTime('2H 45:30', periods),
          p2: parseSeekTime('P2 45:30', periods), onlySecond: parseSeekTime('90:00', periods),
          firstOnly: parseSeekTime('1H 90:00', periods),
              bad: parseSeekTime('45:61', periods), none: parseSeekTime('45:30', []),
          back: clockToMatch(2730000 + 323200, periods), gap: clockToMatch(3023100, periods),
          forward: matchToClock(2, 2730000, periods), unknown: matchToClock(3, 0, periods),
          labels: [periodLabel(1), periodLabel(2), periodLabel(9)],
        };
    }""")
    assert result["plain"] == 2730000
    assert result["second"] == result["p2"] == 2730000 + 323200
    assert result["onlySecond"] == 5400000 + 323200
    assert result["firstOnly"] is None and result["bad"] is None and result["none"] is None
    assert result["back"] == {"period": 2, "timestamp_ms": 2730000}
    assert result["gap"] is None
    assert result["forward"] == 3053200 and result["unknown"] is None
    assert result["labels"] == ["1st Half", "2nd Half", "—"]
    page.close()
