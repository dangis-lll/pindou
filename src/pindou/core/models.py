from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class PaletteColor:
    brand: str
    code: str
    name: str
    display_hex: str
    series: str = "starter"
    source: str = "built-in starter palette"
    version: str = "1"
    verified: bool = False

    @property
    def id(self) -> str:
        return f"{self.brand}:{self.code}"

    @property
    def rgb(self) -> tuple[int, int, int]:
        value = self.display_hex.lstrip("#")
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


@dataclass(slots=True)
class Palette:
    brand: str
    colors: list[PaletteColor]
    set_name: str = "全部可用色"
    _rgb_values: Any = field(init=False, repr=False)
    _lab_values: Any = field(init=False, repr=False)
    _oklab_values: Any = field(init=False, repr=False)

    def __post_init__(self) -> None:
        import numpy as np
        from .color_space import srgb_to_lab, srgb_to_oklab
        self._rgb_values = np.asarray([color.rgb for color in self.colors], dtype=np.uint8).reshape((-1, 3))
        self._lab_values = srgb_to_lab(self._rgb_values)
        self._oklab_values = srgb_to_oklab(self._rgb_values)

    def by_id(self) -> dict[str, PaletteColor]:
        return {color.id: color for color in self.colors}

    @property
    def rgb_values(self):  # noqa: ANN201
        return self._rgb_values

    @property
    def lab_values(self):  # noqa: ANN201
        return self._lab_values

    @property
    def oklab_values(self):  # noqa: ANN201
        return self._oklab_values


@dataclass(frozen=True, slots=True)
class PaletteSet:
    brand: str
    name: str
    color_codes: tuple[str, ...]

    def apply(self, palette: Palette) -> Palette:
        if palette.brand != self.brand:
            raise ValueError(f"套装 {self.name} 不属于 {palette.brand}")
        allowed = set(self.color_codes)
        return Palette(palette.brand, [color for color in palette.colors if color.code in allowed], self.name)


@dataclass(slots=True)
class InventoryItem:
    color_id: str
    quantity: int = 0
    reserved: int = 0
    pack_size: int = 1000
    note: str = ""

    @property
    def available(self) -> int:
        return max(0, self.quantity - self.reserved)


@dataclass(slots=True)
class Inventory:
    name: str = "工作室"
    items: dict[str, InventoryItem] = field(default_factory=dict)

    def available(self, color_id: str) -> int:
        item = self.items.get(color_id)
        return item.available if item else 0


@dataclass(slots=True)
class BoardSpec:
    name: str = "29 × 29 标准板"
    columns: int = 29
    rows: int = 29
    bead_mm: float = 5.0
    boards_x: int = 1
    boards_y: int = 1

    @property
    def grid_width(self) -> int:
        return self.columns * self.boards_x

    @property
    def grid_height(self) -> int:
        return self.rows * self.boards_y


@dataclass(slots=True)
class GenerationProfile:
    image_type: str = "自动"
    target: str = "干净"
    # Kept in the project format for backwards compatibility. The desktop UI
    # now always fills this with the selected color system's complete size.
    max_colors: int = 291
    inventory_policy: str = "忽略库存"
    fit_mode: str = "裁剪铺满"
    dither_strength: float = 0.0
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    color_temperature: float = 0.0
    rotation: int = 0
    mirror_horizontal: bool = False
    remove_background: bool = False
    background_tolerance: float = 28.0
    crop_rect: tuple[float, float, float, float] | None = None


@dataclass(slots=True)
class PatternGrid:
    width: int
    height: int
    cells: list[str | None]

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1:
            raise ValueError("网格尺寸必须大于 0")
        if len(self.cells) != self.width * self.height:
            raise ValueError("网格数据与尺寸不一致")

    @classmethod
    def empty(cls, width: int, height: int) -> "PatternGrid":
        return cls(width, height, [None] * (width * height))

    def index(self, x: int, y: int) -> int:
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError((x, y))
        return y * self.width + x

    def get(self, x: int, y: int) -> str | None:
        return self.cells[self.index(x, y)]

    def set(self, x: int, y: int, value: str | None) -> None:
        self.cells[self.index(x, y)] = value

    def counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for color_id in self.cells:
            if color_id is not None:
                result[color_id] = result.get(color_id, 0) + 1
        return result

    def copy(self) -> "PatternGrid":
        return PatternGrid(self.width, self.height, self.cells.copy())

    def placed_on(self, width: int, height: int, offset_x: int = 0, offset_y: int = 0) -> "PatternGrid":
        """Place this grid on an empty canvas and keep only the overlap."""
        result = PatternGrid.empty(width, height)
        source_x0 = max(0, -offset_x); source_y0 = max(0, -offset_y)
        source_x1 = min(self.width, width - offset_x); source_y1 = min(self.height, height - offset_y)
        if source_x0 >= source_x1 or source_y0 >= source_y1:
            return result
        copy_width = source_x1 - source_x0
        for source_y in range(source_y0, source_y1):
            destination_y = source_y + offset_y
            source_start = source_y * self.width + source_x0
            destination_start = destination_y * width + source_x0 + offset_x
            result.cells[destination_start : destination_start + copy_width] = self.cells[source_start : source_start + copy_width]
        return result

    def resized_from_top_left(self, width: int, height: int) -> "PatternGrid":
        """Resize the canvas using the top-left cell as the fixed origin."""
        return self.placed_on(width, height)

    def iter_positions(self, color_id: str) -> Iterable[tuple[int, int]]:
        for index, value in enumerate(self.cells):
            if value == color_id:
                yield index % self.width, index // self.width


@dataclass(slots=True)
class BuildSession:
    color_order: list[str] = field(default_factory=list)
    current_index: int = 0
    completed_colors: set[str] = field(default_factory=set)
    completed_cells: set[int] = field(default_factory=set)


@dataclass(slots=True)
class PatternProject:
    name: str
    board: BoardSpec
    palette_brand: str
    grid: PatternGrid
    palette_colors: list[dict[str, Any]] = field(default_factory=list)
    palette_set_name: str = ""
    profile: GenerationProfile = field(default_factory=GenerationProfile)
    build: BuildSession = field(default_factory=BuildSession)
    inventory_profile: str = ""
    inventory_reservation: dict[str, int] = field(default_factory=dict)
    inventory_deducted: bool = False
    source_image: str | None = None
    edit_history_summary: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    modified_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def touch(self) -> None:
        self.modified_at = datetime.now(timezone.utc).isoformat()

    def record_history(self, label: str) -> None:
        label = label.strip()
        if label:
            self.edit_history_summary = (self.edit_history_summary + [label])[-100:]
            self.touch()

    def normalize_build(self) -> None:
        counts = self.grid.counts(); valid_colors = set(counts)
        order: list[str] = []; seen: set[str] = set()
        for color_id in self.build.color_order:
            if color_id in valid_colors and color_id not in seen:
                order.append(color_id); seen.add(color_id)
        order.extend(color_id for color_id in counts if color_id not in seen)
        self.build.color_order = order
        occupied = {index for index, value in enumerate(self.grid.cells) if value is not None}
        self.build.completed_cells.intersection_update(occupied)
        self.build.completed_colors.intersection_update(valid_colors)
        for color_id in valid_colors:
            positions = {self.grid.index(x, y) for x, y in self.grid.iter_positions(color_id)}
            if positions and positions.issubset(self.build.completed_cells):
                self.build.completed_colors.add(color_id)
            else:
                self.build.completed_colors.discard(color_id)
        self.build.current_index = max(0, min(self.build.current_index, max(0, len(order) - 1)))

    def capture_palette(self, palette: Palette) -> None:
        self.palette_brand = palette.brand
        self.palette_set_name = palette.set_name
        self.palette_colors = [asdict(color) for color in palette.colors]

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["build"]["completed_colors"] = sorted(self.build.completed_colors)
        value["build"]["completed_cells"] = sorted(self.build.completed_cells)
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "PatternProject":
        grid = PatternGrid(**value["grid"])
        board = BoardSpec(**value["board"])
        raw_profile = dict(value.get("profile", {}))
        if raw_profile.get("crop_rect") is not None:
            raw_profile["crop_rect"] = tuple(raw_profile["crop_rect"])
        profile = GenerationProfile(**raw_profile)
        raw_build = value.get("build", {})
        build = BuildSession(
            color_order=list(raw_build.get("color_order", [])),
            current_index=int(raw_build.get("current_index", 0)),
            completed_colors=set(raw_build.get("completed_colors", [])),
            completed_cells=set(raw_build.get("completed_cells", [])),
        )
        project = cls(
            name=value["name"], board=board, palette_brand=value["palette_brand"],
            grid=grid, palette_colors=list(value.get("palette_colors", [])),
            palette_set_name=value.get("palette_set_name", ""), profile=profile, build=build,
            inventory_profile=value.get("inventory_profile", ""),
            inventory_reservation={str(k): int(v) for k, v in value.get("inventory_reservation", {}).items()},
            inventory_deducted=bool(value.get("inventory_deducted", False)),
            source_image=value.get("source_image"),
            edit_history_summary=[str(item) for item in value.get("edit_history_summary", [])][-100:],
            created_at=value.get("created_at", datetime.now(timezone.utc).isoformat()),
            modified_at=value.get("modified_at", datetime.now(timezone.utc).isoformat()),
        )
        project.normalize_build(); return project
