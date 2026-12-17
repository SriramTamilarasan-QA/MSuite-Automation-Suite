from tests.test_locator_discovery import _probe_usage_filters


def test_usage_probe_resets_before_each_consumer_filter():
    class VisibleFilter:
        def count(self):
            return 1

        def is_visible(self):
            return True

    class FakePage:
        FILTER_BUTTONS = {"All": "all"}

        def __init__(self):
            self.page = self
            self.selected = None
            self.calls = []

        def locator(self, selector):
            return VisibleFilter()

        def select_usage_filter(self, name):
            if name != "All":
                assert self.selected == "All", "consumer filters must run independently"
            self.selected = name
            self.calls.append(name)
            return (1, ["document"])

        def visible_document_type_badges(self):
            return [("document", {"de", "los", "rules"})]

        def expected_names_from_badges(self, baseline, filters):
            return ["document"]

        def assert_visible_names_match_badges(self, name, expected, actual):
            assert expected == actual

        def assert_filter_visually_selected(self, name):
            assert self.selected == name

    page = FakePage()
    _probe_usage_filters(page)
    assert page.calls == [
        "All", "All", "Used downstream", "All", "DE", "All", "LOS",
        "All", "Rules", "All",
    ]