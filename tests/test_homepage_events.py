from datetime import date, timedelta
from threading import Event

from mariana.homepage import HomepageArticle, HomepageConfiguration, HomepageService
from mariana.homepage_events import FollowedShows, official_ticket_link
from mariana.web_home import browser_homepage


def test_dates_require_single_music_attraction_and_confirmed_billing():
    class State:
        def __init__(self):
            self.records = {}

        def get_state(self, key):
            return self.records.get(key)

        def set_state(self, key, value):
            self.records[key] = value

    music = [{"segment": {"name": "Music"}}]
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    class Dates(FollowedShows):
        def _request(self, session, route, params, key, cancelled):
            if route == "attractions":
                name = params["keyword"]
                ids = ["confirmed", "other"] if name == "Ambiguous" else ["confirmed"]
                return {"_embedded": {"attractions": [
                    {"name": name, "id": identifier, "classifications": music} for identifier in ids
                ]}}
            assert params["attractionId"] == "confirmed"
            def show(identifier, billed, status):
                return {
                    "name": identifier,
                    "url": "https://www.ticketmaster.com/concert/event/" + identifier + "?tracking=1",
                    "classifications": music,
                    "dates": {"start": {"localDate": tomorrow}, "status": {"code": status}},
                    "_embedded": {"attractions": [{"id": billed}],
                                  "venues": [{"name": "Forum", "city": {"name": "Example City"}}]},
                }
            return {"_embedded": {"events": [
                show("ok", "confirmed", "onsale"), show("wrong", "other", "onsale"),
                show("cancelled", "confirmed", "cancelled"),
            ]}}

    state = State()
    follows = {"one": "Chosen", "two": "Ambiguous"}
    calendar = Dates(state, lambda: "fixture-key")
    calendar.refresh(follows, Event())
    cards = calendar.cards(follows, lambda value, maximum: value)
    assert [card["title"] for card in cards] == ["ok"]
    assert cards[0]["summary"] == "Chosen · Forum · Example City"
    assert cards[0]["link"].endswith("/event/ok")
    assert calendar.cards({"two": "Ambiguous"}, lambda value, maximum: value) == []
    assert official_ticket_link("https://www.ticketmaster.com.example.org/event/x") is None


def test_followed_news_and_dates_are_private_to_library_sharing():
    class Shows:
        def cards(self, followed, text):
            return [{"id": "show:fixture", "title": "Example Artist at the Forum", "source": "Ticketmaster",
                     "summary": "Example Artist · Forum", "published_at": "2030-01-01",
                     "link": "https://www.ticketmaster.com/event/example", "image_key": None, "image_mime": None}]

    service = HomepageService(
        configuration=HomepageConfiguration(online_enabled=True),
        follows=lambda: {"example": "Example Artist"}, shows=Shows(),
    )
    service._articles = (
        HomepageArticle("first", "Example Artist announces record", "New music",
                        "Pitchfork", "https://pitchfork.com/news/example-artist/"),
        HomepageArticle("second", "The Example Artists compilation", "Another story",
                        "Pitchfork", "https://pitchfork.com/news/example-artists/"),
    )
    public = {section["key"]: section["items"] for section in browser_homepage(service)["sections"]}
    shared = {section["key"]: section["items"]
              for section in browser_homepage(service, share_library=True)["sections"]}
    assert "following-news" not in public and "on-tour" not in public
    assert public["culture"] == []
    assert [item["link"] for item in public["pitchfork-news"]] == [
        "https://pitchfork.com/news/example-artist/",
        "https://pitchfork.com/news/example-artists/",
    ]
    assert [item["id"] for item in shared["following-news"]] == ["follow:editorial:first"]
    assert shared["on-tour"][0]["link"] == "https://www.ticketmaster.com/event/example"
    service.close()
