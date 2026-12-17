from pages.classification_hil_page import ClassificationHILPage


def test_expected_document_types_are_derived_from_static_badges():
    document_badges = [
        ("DE only", {"de"}),
        ("Rules only", {"rules"}),
        ("DE and Rules", {"de", "rules"}),
        ("LOS only", {"los"}),
        ("Untagged", set()),
    ]

    assert ClassificationHILPage.expected_names_from_badges(
        document_badges, {"All"}
    ) == ["DE only", "Rules only", "DE and Rules", "LOS only", "Untagged"]
    assert ClassificationHILPage.expected_names_from_badges(
        document_badges, {"Used downstream"}
    ) == ["DE only", "Rules only", "DE and Rules", "LOS only"]
    assert ClassificationHILPage.expected_names_from_badges(
        document_badges, {"DE"}
    ) == ["DE only", "DE and Rules"]
    assert ClassificationHILPage.expected_names_from_badges(
        document_badges, {"Rules"}
    ) == ["Rules only", "DE and Rules"]
    assert ClassificationHILPage.expected_names_from_badges(
        document_badges, {"LOS"}
    ) == ["LOS only"]
    assert ClassificationHILPage.expected_names_from_badges(
        document_badges, {"DE", "Rules"}
    ) == ["DE only", "Rules only", "DE and Rules"]
