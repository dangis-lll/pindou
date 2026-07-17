from __future__ import annotations

from pindou.core.models import BoardSpec, InventoryItem, PatternGrid, PatternProject
from pindou.persistence.repository import AppRepository
from pindou.ui.context import AppContext


def test_inventory_profiles_are_independent(tmp_path) -> None:
    repository = AppRepository(tmp_path / "app.sqlite3")
    travel = repository.create_inventory_profile("随身盒")
    travel.items["MARD:A01"] = InventoryItem("MARD:A01", quantity=83)
    repository.save_inventory(travel)
    assert repository.list_inventory_profiles() == ["工作室", "随身盒"]
    assert repository.load_inventory("随身盒").available("MARD:A01") == 83
    assert repository.load_inventory("工作室").available("MARD:A01") == 0
    repository.add_recent(str(tmp_path / "one.pindou"))
    assert repository.list_recent() == [str(tmp_path / "one.pindou")]


def test_opening_reserved_project_switches_to_its_inventory_profile(tmp_path) -> None:
    repository = AppRepository(tmp_path / "app.sqlite3")
    travel = repository.create_inventory_profile("随身盒")
    travel.items["MARD:A1"] = InventoryItem("MARD:A1", quantity=20, reserved=2)
    repository.save_inventory(travel)
    context = AppContext(repository)
    project = PatternProject("预留项目", BoardSpec(columns=1, rows=1), "MARD", PatternGrid(1, 1, ["MARD:A1"]))
    project.inventory_profile = "随身盒"; project.inventory_reservation = {"MARD:A1": 1}
    context.set_project(project)
    assert context.inventory.name == "随身盒"
    assert context.inventory.items["MARD:A1"].reserved == 2


def test_inventory_save_removes_migrated_stale_id(tmp_path) -> None:
    repository = AppRepository(tmp_path / "app.sqlite3")
    inventory = repository.load_inventory("工作室")
    inventory.items["X:OLD"] = InventoryItem("X:OLD", quantity=5); repository.save_inventory(inventory)
    item = inventory.items.pop("X:OLD"); item.color_id = "X:NEW"; inventory.items["X:NEW"] = item
    repository.save_inventory(inventory); restored = repository.load_inventory("工作室")
    assert "X:OLD" not in restored.items
    assert restored.items["X:NEW"].quantity == 5
