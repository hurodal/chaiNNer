from __future__ import annotations

import numpy as np

from nodes.impl.resize import ResizeFilter, resize
from nodes.properties.inputs import (
    EnumInput,
    ImageInput,
    NumberInput,
    ResizeFilterInput,
)
from nodes.properties.outputs import ImageOutput
from nodes.utils.utils import get_h_w_c, round_half_up

from .. import resize_group
from .resize_to_side import ResizeCondition


def resize_to_fit_conditional(
    w: int, h: int, target_w: int, target_h: int, condition: ResizeCondition
) -> tuple[int, int]:
    """
    Computes the largest size with the same aspect ratio as (w, h) that fits
    inside (target_w, target_h). The limiting side lands exactly on its target.
    """
    # Scale factor is min(target_w / w, target_h / h). Compare via cross
    # multiplication to avoid floating point error.
    width_limited = target_w * h <= target_h * w

    if condition == ResizeCondition.DOWNSCALE:
        # only resize if the image does not already fit in the box
        if w <= target_w and h <= target_h:
            return w, h
    elif condition == ResizeCondition.UPSCALE:
        # only resize if the image is smaller than the box on both sides
        if w >= target_w or h >= target_h:
            return w, h
    elif condition != ResizeCondition.BOTH:
        raise RuntimeError(f"Unknown condition {condition}")

    if width_limited:
        return target_w, max(round_half_up((target_w / w) * h), 1)
    else:
        return max(round_half_up((target_h / h) * w), 1), target_h


@resize_group.register(
    schema_id="chainner:image:resize_to_fit",
    name="Resize To Fit",
    description=(
        "Resize an image so that it fits inside the given width and height "
        "while keeping aspect ratio. Can downscale and/or upscale. "
        "Auto uses box for downsampling and lanczos for upsampling."
    ),
    icon="MdOutlinePhotoSizeSelectLarge",
    inputs=[
        ImageInput(),
        NumberInput("Width", default=1920, min=1, unit="px").with_id(1),
        NumberInput("Height", default=1080, min=1, unit="px").with_id(2),
        EnumInput(
            ResizeCondition,
            option_labels={
                ResizeCondition.BOTH: "Upscale And Downscale",
                ResizeCondition.UPSCALE: "Upscale Only",
                ResizeCondition.DOWNSCALE: "Downscale Only",
            },
        ).with_id(4),
        ResizeFilterInput().with_id(3),
    ],
    outputs=[
        ImageOutput(
            image_type="""
                struct Size { width: uint, height: uint }

                let w = Input0.width;
                let h = Input0.height;
                let tw = Input1;
                let th = Input2;
                let condition = Input4;

                let same = Size { width: w, height: h };

                let scaled = if tw * h <= th * w {
                    Size {
                        width: tw,
                        height: max(round((tw / w) * h), 1)
                    }
                } else {
                    Size {
                        width: max(round((th / h) * w), 1),
                        height: th
                    }
                };

                let outSize = match condition {
                    ResizeCondition::Both => scaled,
                    ResizeCondition::Downscale => if w <= tw {
                        if h <= th { same } else { scaled }
                    } else { scaled },
                    ResizeCondition::Upscale => if w >= tw { same } else {
                        if h >= th { same } else { scaled }
                    }
                };

                Image {
                    width: outSize.width,
                    height: outSize.height,
                    channels: Input0.channels
                }
                """,
            assume_normalized=True,
        )
    ],
)
def resize_to_fit_node(
    img: np.ndarray,
    target_width: int,
    target_height: int,
    condition: ResizeCondition,
    filter: ResizeFilter,
) -> np.ndarray:
    h, w, _ = get_h_w_c(img)
    out_dims = resize_to_fit_conditional(
        w, h, target_width, target_height, condition
    )

    return resize(img, out_dims, filter)
