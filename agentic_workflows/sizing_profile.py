"""The one owner of the numbers behind each sizing profile.

A leaf module: it holds the numbers and nothing else, so the plan check, the
review-fix partition, and the code packet read one source instead of each
restating a band. `claude` keeps the larger-model bands; `flash` is the
smaller-model profile.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SizingProfile(StrEnum):
    CLAUDE = "claude"
    FLASH = "flash"


@dataclass(frozen=True)
class ProfileLimits:
    """Every size number one profile sets; `None` means the profile has no such limit."""

    build_floor: int
    build_ceiling: int | None
    side_ceiling: int
    fix_min_lines: int
    fix_max_lines: int
    fix_max_files: int | None
    target_files: tuple[int, int] | None
    full_owned_bodies: bool

    def __post_init__(self) -> None:
        """Refuse an inverted band, which would make a partition or plan
        check silently accept or reject everything."""
        problems = [
            message
            for broken, message in (
                (
                    self.fix_max_lines < self.fix_min_lines,
                    "fix_max_lines is below fix_min_lines",
                ),
                (
                    self.build_ceiling is not None
                    and self.build_ceiling < self.build_floor,
                    "build_ceiling is below build_floor",
                ),
                (
                    self.target_files is not None
                    and self.target_files[0] > self.target_files[1],
                    "target_files is not ordered low to high",
                ),
                (
                    self.fix_max_files is not None and self.fix_max_files < 1,
                    "fix_max_files is below 1",
                ),
            )
            if broken
        ]
        if problems:
            raise ValueError(f"invalid profile limits: {'; '.join(problems)}")


_LIMITS: dict[SizingProfile, ProfileLimits] = {
    SizingProfile.CLAUDE: ProfileLimits(
        build_floor=2000,
        build_ceiling=None,
        side_ceiling=800,
        fix_min_lines=800,
        fix_max_lines=1200,
        fix_max_files=None,
        target_files=None,
        full_owned_bodies=False,
    ),
    SizingProfile.FLASH: ProfileLimits(
        build_floor=400,
        build_ceiling=1000,
        side_ceiling=800,
        fix_min_lines=300,
        fix_max_lines=600,
        fix_max_files=8,
        target_files=(10, 12),
        full_owned_bodies=True,
    ),
}


def _unknown_profile(value: object) -> ValueError:
    valid = ", ".join(f"`{profile.value}`" for profile in SizingProfile)
    return ValueError(
        f"unknown sizing profile {value!r}; the valid profiles are {valid}"
    )


def limits(profile: SizingProfile) -> ProfileLimits:
    """The profile's numbers; a value that is not a `SizingProfile` fails
    naming it, never a bare `KeyError`."""
    try:
        return _LIMITS[profile]
    except (KeyError, TypeError):
        raise _unknown_profile(profile) from None


def parse_profile(text: str) -> SizingProfile:
    """Name a profile from its text, failing fast on anything else."""
    try:
        return SizingProfile(text)
    except ValueError:
        raise _unknown_profile(text) from None
