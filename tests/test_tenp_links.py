from podcasts.tenp.links import parse_our_links, parse_show_links

NOTES = ("<p>NEXT SHOW'S GAME</p><p>SHOW LINKS</p><p>Insert Coin App</p><p>https://www.insert-coin.app/</p>"
         "<p>Nova Storm - https://novaswarm.tinyfoundry.app/</p>"
         "<p>OUR LINKS</p><p>SHAUN</p><p>https://x.com/ShaunHolley</p><p>https://www.youtube.com/@ShaunsArcade</p>"
         "<p>PODCAST PDF GUIDE</p><p>https://tinyurl.com/x</p>")


def test_show_links_stop_at_our_links():
    assert parse_show_links(NOTES) == [("Insert Coin App", "https://www.insert-coin.app/"),
                                       ("Nova Storm", "https://novaswarm.tinyfoundry.app/")]


def test_our_links_grouped_by_platform():
    groups = dict(parse_our_links(NOTES))
    assert groups["Shaun"] == [("X", "https://x.com/ShaunHolley"), ("YouTube", "https://www.youtube.com/@ShaunsArcade")]
    assert groups["More"] == [("PODCAST PDF GUIDE", "https://tinyurl.com/x")]


def test_no_blocks():
    assert parse_show_links("nothing here") == [] and parse_our_links("nothing here") == []
