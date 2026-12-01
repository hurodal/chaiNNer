from api import BaseInput

from ...impl.icc import IccProfileData


class IccProfileInput(BaseInput):
    """Input for an ICC color profile"""

    def __init__(self, label: str = "ICC Profile"):
        super().__init__("IccProfile", label)
        self.associated_type = IccProfileData
