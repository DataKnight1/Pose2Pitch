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
    assert result["html"] == '&lt;img src=&quot;x&quot;&gt;&amp;'
    page.close()
