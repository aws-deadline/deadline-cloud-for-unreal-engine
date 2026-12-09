# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import importlib
import os
import sys
import types
from unittest.mock import MagicMock, patch

import pytest

_SETTINGS_DIR = os.path.join(os.path.dirname(__file__), "../../../src/unreal_plugin/Content/Python")


class _FakeUnrealModule(types.ModuleType):
    """``unreal`` with real classes where settings.py needs them, and mocks elsewhere."""

    def __getattr__(self, name: str) -> MagicMock:
        value = MagicMock(name=f"unreal.{name}")
        setattr(self, name, value)
        return value


class _AwsEntity:
    def __init__(self) -> None:
        self.id = ""
        self.name = ""


@pytest.fixture(autouse=True)
def deadline_config(tmp_path, monkeypatch):
    """A Deadline Cloud config of the test's own, so the tests never read or write the user's."""
    path = tmp_path / "deadline_config"
    monkeypatch.setenv("DEADLINE_CONFIG_FILE_PATH", str(path))
    return path


@pytest.fixture
def settings_module():
    """Import settings.py against a minimal fake ``unreal`` module."""
    fake_unreal = _FakeUnrealModule("unreal")
    fake_unreal.UnrealAwsEntity = _AwsEntity  # type: ignore[attr-defined]
    fake_unreal.DeadlineCloudSettingsLibrary = type(  # type: ignore[attr-defined]
        "DeadlineCloudSettingsLibrary", (), {}
    )
    fake_unreal.uclass = lambda *a, **k: (lambda cls: cls)  # type: ignore[attr-defined]
    fake_unreal.ufunction = lambda *a, **k: (lambda fn: fn)  # type: ignore[attr-defined]
    with patch.dict(sys.modules, {"unreal": fake_unreal}):
        sys.path.insert(0, _SETTINGS_DIR)
        try:
            sys.modules.pop("settings", None)
            module = importlib.import_module("settings")
            yield module
        finally:
            sys.path.remove(_SETTINGS_DIR)
            sys.modules.pop("settings", None)


def test_get_farms_keeps_farms_without_display_name(settings_module):
    """Farms reached only through a queue or fleet membership come back without a name."""
    farms = [
        {"farmId": "farm-1", "displayName": "Render Farm", "region": "us-west-2"},
        {"farmId": "farm-2", "region": "us-west-2"},
    ]
    library = settings_module.DeadlineCloudSettingsLibraryImplementation.__new__(
        settings_module.DeadlineCloudSettingsLibraryImplementation
    )
    with patch.object(settings_module.api, "list_farms", MagicMock(return_value={"farms": farms})):
        result = library.get_farms()
    assert [(e.id, e.name) for e in result] == [
        ("farm-1", "Render Farm"),
        ("farm-2", "farm-2"),
    ]


FARMS = [
    {"farmId": "farm-1", "displayName": "Render Farm", "region": "us-west-2"},
    # Reached only through a queue membership, in another region than the profile's.
    {"farmId": "farm-2", "region": "eu-west-1"},
]


def _library(settings_module):
    return settings_module.DeadlineCloudSettingsLibraryImplementation.__new__(
        settings_module.DeadlineCloudSettingsLibraryImplementation
    )


def _list_farms(settings_module):
    return patch.object(settings_module.api, "list_farms", MagicMock(return_value={"farms": FARMS}))


def test_choosing_a_farm_saves_the_region_it_was_listed_in(settings_module):
    """The library then lists the farm's queues and storage profiles, and submits, there."""
    from deadline.client.config import config_file

    library = _library(settings_module)
    with _list_farms(settings_module):
        library.get_farms()
    library.set_aws_string_config_setting("defaults.farm_id", "farm-2")
    assert config_file.get_setting("defaults.farm_id") == "farm-2"
    assert config_file.get_setting("defaults.farm_region") == "eu-west-1"

    library.set_aws_string_config_setting("defaults.farm_id", "farm-1")
    assert config_file.get_setting("defaults.farm_region") == "us-west-2"


def test_listing_farms_saves_the_default_farms_region_if_it_isnt_saved(settings_module):
    """A default farm chosen before the plugin saved regions gets its region the next time."""
    from deadline.client.config import config_file

    config_file.set_setting("defaults.farm_id", "farm-2")
    assert config_file.get_setting("defaults.farm_region") == ""
    with _list_farms(settings_module):
        _library(settings_module).get_farms()
    assert config_file.get_setting("defaults.farm_region") == "eu-west-1"


def test_a_farm_listed_without_a_region_keeps_the_saved_one(settings_module):
    from deadline.client.config import config_file

    config_file.set_setting("defaults.farm_id", "farm-3")
    config_file.set_setting("defaults.farm_region", "ap-south-1")
    farms = {"farms": [{"farmId": "farm-3", "displayName": "Old"}]}
    library = _library(settings_module)
    with patch.object(settings_module.api, "list_farms", MagicMock(return_value=farms)):
        library.get_farms()
    library.set_aws_string_config_setting("defaults.farm_id", "farm-3")
    assert config_file.get_setting("defaults.farm_region") == "ap-south-1"
