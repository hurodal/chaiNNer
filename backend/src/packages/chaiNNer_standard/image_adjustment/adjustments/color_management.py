from __future__ import annotations

from enum import Enum
from pathlib import Path

import numpy as np

import navi
from nodes.groups import Condition, enabled_if_group, if_enum_group
from nodes.impl.icc import IccProfileData
from nodes.impl.icc_convert import (
    INTENT_ABSOLUTE_COLORIMETRIC,
    INTENT_PERCEPTUAL,
    INTENT_RELATIVE_COLORIMETRIC,
    INTENT_SATURATION,
    builtin_profile,
    convert_between_profiles,
    load_profile_file,
    profiles_equivalent,
)
from nodes.properties.inputs import (
    BoolInput,
    DropDownGroup,
    EnumInput,
    IccFileInput,
    IccProfileInput,
    ImageInput,
)
from nodes.properties.outputs import IccProfileOutput, ImageOutput

from .. import adjustments_group


class ColorMode(Enum):
    ASSIGN = "assign"
    CONVERT = "convert"


class TargetProfile(Enum):
    SRGB = "srgb"
    ADOBE_RGB = "adobe_rgb"
    DISPLAY_P3 = "display_p3"
    PROPHOTO_RGB = "prophoto_rgb"
    REC709 = "rec709"
    REC2020 = "rec2020"
    ECI_RGB_V2 = "eci_rgb_v2"
    HRGB_HDTV_REC709 = "hrgb_hdtv_rec709"
    HRGB_PRO_G22_D50 = "hrgb_pro_g22_d50"
    HRGB_PRO_LSTAR_D50 = "hrgb_pro_lstar_d50"
    HRGB_PRO_LIGHTROOM = "hrgb_pro_lightroom"
    GRAY_22 = "gray_gamma_22"
    GRAY_18 = "gray_gamma_18"
    SGRAY = "sgray"
    CUSTOM = "custom"


class RenderingIntent(Enum):
    PERCEPTUAL = INTENT_PERCEPTUAL
    RELATIVE_COLORIMETRIC = INTENT_RELATIVE_COLORIMETRIC
    SATURATION = INTENT_SATURATION
    ABSOLUTE_COLORIMETRIC = INTENT_ABSOLUTE_COLORIMETRIC


@adjustments_group.register(
    schema_id="chainner:image:color_management",
    name="Color Management",
    description=[
        "Assign an ICC color profile to an image, or convert the image to a different ICC profile.",
        "- **Assign Profile** only labels the image with the profile. The pixel values do not change, but the image will look different, because the same values now mean other colors. If the image already had a profile, it is replaced.",
        "- **Convert to Profile** changes the pixel values so that the colors look the same in the new profile. It needs to know the profile the image is in, so it is only available if the image has one. If it has none, first use **Assign Profile** to give it one, and connect the `ICC Profile` output to the `Image Profile` input of another `Color Management` node.",
        "If the image already is in the profile it is converted to, it passes through unchanged.",
        "The **Skip** options let images pass through unchanged, which is useful for batches where only some of the images need processing. A skipped image keeps its own profile (or none).",
        "Connect the `ICC Profile` output to the `ICC Profile` input of `Save Image` to embed the profile in the saved file.",
        "Supported are RGB and grayscale profiles. CMYK profiles, and images with indexed colors, Lab, HSL or web colors are not supported.",
    ],
    icon="MdPalette",
    inputs=[
        ImageInput(),
        IccProfileInput("Image Profile")
        .with_id(1)
        .make_optional()
        .with_docs(
            "The ICC profile of the image, e.g. from the `ICC Profile` output of `Load Image` (or of another `Color Management` node).",
            "It is needed to convert. If the image has no profile, `Convert to Profile` is not available.",
        ),
        EnumInput(
            ColorMode,
            "Mode",
            default=ColorMode.ASSIGN,
            option_labels={
                ColorMode.ASSIGN: "Assign Profile",
                ColorMode.CONVERT: "Convert to Profile",
            },
            # converting needs to know the profile of the image
            conditions={
                ColorMode.CONVERT: Condition.type(1, "IccProfile { size: int(1..) }")
            },
            preferred_style="tabs",
        ).with_id(2),
        EnumInput(
            TargetProfile,
            "Profile",
            default=TargetProfile.SRGB,
            option_labels={
                TargetProfile.SRGB: "sRGB",
                TargetProfile.ADOBE_RGB: "Adobe RGB (1998)",
                TargetProfile.DISPLAY_P3: "Display P3",
                TargetProfile.PROPHOTO_RGB: "ProPhoto RGB",
                TargetProfile.REC709: "Rec. 709",
                TargetProfile.REC2020: "Rec. 2020",
                TargetProfile.ECI_RGB_V2: "eciRGB v2",
                TargetProfile.HRGB_HDTV_REC709: "H-RGB HDTV Rec709",
                TargetProfile.HRGB_PRO_G22_D50: "H-RGB Pro G22 D50",
                TargetProfile.HRGB_PRO_LSTAR_D50: "H-RGB Pro L-Star D50",
                TargetProfile.HRGB_PRO_LIGHTROOM: "H-RGB Pro Lightroom",
                TargetProfile.GRAY_22: "Gray Gamma 2.2",
                TargetProfile.GRAY_18: "Gray Gamma 1.8",
                TargetProfile.SGRAY: "sGray",
                TargetProfile.CUSTOM: "ICC file...",
            },
            categories=[
                DropDownGroup("RGB", start_at=TargetProfile.SRGB),
                DropDownGroup("H-RGB", start_at=TargetProfile.HRGB_HDTV_REC709),
                DropDownGroup("Grayscale", start_at=TargetProfile.GRAY_22),
                DropDownGroup("Other", start_at=TargetProfile.CUSTOM),
            ],
        )
        .with_id(3)
        .with_docs(
            "The profile to assign or to convert to.",
            "Converting an RGB image to a gray profile gives a grayscale image (the alpha channel is dropped), and converting a grayscale image to an RGB profile gives an RGB image.",
            "Rec. 709 and Rec. 2020 use the BT.709 transfer curve, and eciRGB v2 uses the L* curve.",
        ),
        # This input is hidden unless "ICC file..." is selected. Inputs that are hidden
        # have no value, and the backend rejects a missing value for any input that is
        # not optional, so it has to be optional. The node checks that a file is selected.
        if_enum_group(3, TargetProfile.CUSTOM)(
            IccFileInput().with_id(4).make_optional()
        ),
        if_enum_group(2, ColorMode.ASSIGN)(
            BoolInput("Skip If Image Has Profile", default=False)
            .with_id(9)
            .with_docs(
                "If the image already has an ICC profile, keep it and do not assign the new one. The image passes through unchanged.",
                "Use it in batches to give a profile only to the images that have none.",
            ),
        ),
        if_enum_group(2, ColorMode.CONVERT)(
            EnumInput(
                RenderingIntent,
                "Rendering Intent",
                default=RenderingIntent.RELATIVE_COLORIMETRIC,
                option_labels={
                    RenderingIntent.PERCEPTUAL: "Perceptual",
                    RenderingIntent.RELATIVE_COLORIMETRIC: "Relative Colorimetric",
                    RenderingIntent.SATURATION: "Saturation",
                    RenderingIntent.ABSOLUTE_COLORIMETRIC: "Absolute Colorimetric",
                },
            )
            .with_id(5)
            .with_docs(
                "How colors that cannot be reproduced in the new profile are handled.",
                "- **Perceptual** compresses the whole range of colors to keep their relationships.",
                "- **Relative Colorimetric** keeps the colors that fit and clips those that do not. White is mapped to white. This is the usual choice.",
                "- **Saturation** keeps colors as vivid as possible.",
                "- **Absolute Colorimetric** also keeps the white point of the original profile (for proofing).",
                "Profiles that only consist of a tone curve and a matrix (sRGB, Adobe RGB, Display P3, most camera profiles...) give the same result with every intent, except for Absolute Colorimetric in rare cases. The intent matters for profiles that use lookup tables, which are converted with 8 bits per channel.",
            ),
            enabled_if_group(
                Condition.enum(
                    5,
                    [
                        RenderingIntent.PERCEPTUAL,
                        RenderingIntent.RELATIVE_COLORIMETRIC,
                        RenderingIntent.SATURATION,
                    ],
                )
            )(
                BoolInput("Black Point Compensation", default=True)
                .with_id(6)
                .with_docs(
                    "Map the darkest black of the original profile to the darkest black of the new profile, so that shadows do not get clipped or washed out.",
                    "It has no effect with Absolute Colorimetric, and none for profiles that already have a perfect black.",
                ),
            ),
            BoolInput("High Quality Processing", default=False)
            .with_id(7)
            .with_docs(
                "Evaluate the tone curves of the profiles exactly for every pixel, instead of using lookup tables. It is slower (about twice as slow, in a 10 megapixel photo 0.4 seconds instead of 0.2), but a little more precise.",
                "For images with 8 bits per channel the difference is not visible (below 0.01 of 255). It can matter for images with 16 bits or floating point values that went through other nodes, and when you convert several times in a row: the lookup tables round values to 1/65535.",
                "It has no effect on profiles that use lookup tables (they are converted with LittleCMS), or if the image already is in the profile it is converted to.",
            ),
            BoolInput("Skip If Image Has No Profile", default=False)
            .with_id(8)
            .with_docs(
                "If the image has no ICC profile, let it pass through unchanged (and without a profile) instead of failing with an error.",
                "Use it in batches where only some of the images have a profile.",
            ),
        ),
        BoolInput("Skip Node", default=False)
        .with_id(10)
        .with_docs(
            "Do nothing: the image and its profile pass through unchanged, whatever the other options are. This is a quick way to turn the node off without disconnecting it.",
        ),
    ],
    outputs=[
        ImageOutput(
            size_as=0,
            image_type=navi.Image(
                # A skipped image keeps its channels, so with the "skip" options the
                # result can also be the channels of the input.
                # Input10: Skip Node, Input8: Skip If Image Has No Profile
                channels="""
                    if Input10 { Input0.channels } else {
                        match Input2 {
                            ColorMode::Assign => Input0.channels,
                            ColorMode::Convert => match Input3 {
                                TargetProfile::Gray22 | TargetProfile::Gray18 | TargetProfile::Sgray => if Input8 { 1 | Input0.channels } else { 1 },
                                TargetProfile::Custom => 1 | 3 | 4,
                                _ => if Input8 {
                                    match Input0.channels { 4 => 4, _ => 3 } | Input0.channels
                                } else {
                                    match Input0.channels { 4 => 4, _ => 3 }
                                }
                            }
                        }
                    }
                    """
            ),
            assume_normalized=True,
        ),
        IccProfileOutput("ICC Profile").with_docs(
            "The profile of the resulting image."
        ),
    ],
)
def color_management_node(
    img: np.ndarray,
    image_profile: IccProfileData | None,
    mode: ColorMode,
    target: TargetProfile,
    profile_file: Path | None,
    skip_if_has_profile: bool,
    intent: RenderingIntent,
    black_point_compensation: bool,
    high_quality: bool,
    skip_if_no_profile: bool,
    skip_node: bool,
) -> tuple[np.ndarray, IccProfileData]:
    has_profile = image_profile is not None and image_profile.size > 0
    # the profile that a skipped image keeps: its own, or none
    own_profile = image_profile if has_profile else IccProfileData()

    # Skipping is decided first, so a skipped node never fails (e.g. because of an
    # ICC file that was not selected) and does not do any work.
    if skip_node:
        return img, own_profile
    if mode == ColorMode.ASSIGN and skip_if_has_profile and has_profile:
        return img, own_profile
    if mode == ColorMode.CONVERT and skip_if_no_profile and not has_profile:
        return img, own_profile

    if target == TargetProfile.CUSTOM:
        if profile_file is None:
            raise ValueError(
                "No ICC profile file was selected. Select a file in 'ICC Profile File'"
                " or choose one of the other profiles."
            )
        destination = load_profile_file(profile_file)
    else:
        destination = builtin_profile(target.value)

    if mode == ColorMode.ASSIGN:
        # the pixels do not change, the image is only labelled with the profile
        return img, destination

    if not has_profile:
        raise ValueError(
            "The image has no ICC profile, so it cannot be converted to another one."
            " Use 'Assign Profile' first to give the image the profile it is in."
        )

    if profiles_equivalent(image_profile, destination):
        # The image already is in that color space, so it passes through unchanged
        # (like multiplying by 1) and keeps its own profile.
        return convert_between_profiles(img, image_profile, destination), image_profile

    result = convert_between_profiles(
        img,
        image_profile,
        destination,
        intent.value,
        black_point_compensation,
        high_quality,
    )
    return result, destination
