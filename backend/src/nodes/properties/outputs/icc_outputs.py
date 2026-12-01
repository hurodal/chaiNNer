from __future__ import annotations

import navi
from api import BaseOutput

from ...impl.icc import IccProfileData


class IccProfileOutput(BaseOutput[IccProfileData]):
    """Output for an ICC color profile. Its size is 0 if the image had none."""

    def __init__(self, label: str = "ICC Profile"):
        super().__init__("IccProfile", label, associated_type=IccProfileData)

    def get_broadcast_type(self, value: IccProfileData):
        return navi.named(
            "IccProfile",
            {
                "size": value.size,
                # 1 if the profile is sRGB, else 0
                "isSrgb": navi.literal(int(value.is_srgb)),
            },
        )
