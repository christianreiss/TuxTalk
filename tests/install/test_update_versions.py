"""Which version the update checker takes for newer (compare_versions)."""
import pytest

from tuxtalk.install.update_checker import compare_versions


@pytest.mark.parametrize("current, latest, newer", [
    ("0.29.0", "v0.30.0", True),
    ("0.30.0", "v0.30.0", False),
    ("0.30.1", "v0.30.0", False),
    ("0.9.0", "v0.10.0", True),         # by number, not as text
    ("0.30", "v0.30.1", True),
])
def test_a_release_is_newer_by_its_numbers(current, latest, newer):
    assert compare_versions(current, latest) is newer


@pytest.mark.parametrize("test_build", ["0.30.0b1", "0.30.0-beta1", "0.30.0rc2"])
def test_a_test_build_is_offered_the_release_of_its_numbers(test_build):
    """A tester's build numbered as the release it leads to wasn't offered
    that release, and stayed on the test build without knowing it."""
    assert compare_versions(test_build, "v0.30.0")
    assert not compare_versions(test_build, "v0.29.0")
    assert not compare_versions("0.30.0", "v" + test_build)


@pytest.mark.parametrize("older, newer", [
    ("0.29.0", "0.30.0+chris.1"),
    ("0.30.0b1", "0.30.0+chris.1"),
    ("0.30.0", "0.30.0+chris.1"),
    ("0.30.0+chris.1", "0.30.0+chris.2"),
    ("0.30.0+chris.9", "0.30.0+chris.10"),
    ("0.30.0+chris.2", "0.30.1"),
    ("0.30.0+chris.2", "0.31.0+chris.1"),
])
def test_this_forks_builds_come_after_the_release_they_are_made_from(older, newer):
    assert compare_versions(older, "v" + newer)
    assert not compare_versions(newer, "v" + older)
    assert not compare_versions(newer, "v" + newer)
