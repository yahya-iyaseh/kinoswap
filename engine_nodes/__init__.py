"""Video Swap's own engine nodes (linked into ComfyUI/custom_nodes by install.sh)."""
import torch


class MaskToBoxes:
    """Each frame's mask becomes the box around it (joined with the boxes of nearby frames so the edges don't jitter).
    Lets a new object take a different shape than the one it replaces: a tall vase where a short mug was."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"mask": ("MASK",), "pad": ("INT", {"default": 0, "min": 0, "max": 512}),
                             "smooth": ("INT", {"default": 2, "min": 0, "max": 16})}}

    RETURN_TYPES = ("MASK",)
    FUNCTION = "run"
    CATEGORY = "videoswap"

    def run(self, mask, pad, smooth):
        if mask.dim() == 2: mask = mask[None]
        n, h, w = mask.shape
        boxes = []
        for m in mask:
            ys, xs = torch.nonzero(m > 0.5, as_tuple=True)
            boxes.append(None if len(ys) == 0 else (int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())))
        out = torch.zeros_like(mask)
        for i, b in enumerate(boxes):
            if b is None: continue  # object out of view: nothing to replace in this frame
            near = [c for c in boxes[max(0, i - smooth):i + smooth + 1] if c]
            y0, y1 = min(c[0] for c in near), max(c[1] for c in near)
            x0, x1 = min(c[2] for c in near), max(c[3] for c in near)
            out[i, max(0, y0 - pad):min(h, y1 + pad + 1), max(0, x0 - pad):min(w, x1 + pad + 1)] = 1
        return (out,)


NODE_CLASS_MAPPINGS = {"VideoSwapMaskToBoxes": MaskToBoxes}
NODE_DISPLAY_NAME_MAPPINGS = {"VideoSwapMaskToBoxes": "Mask to boxes (Video Swap)"}


if __name__ == "__main__":  # self-check: a moving square becomes boxes; an empty frame stays empty
    m = torch.zeros(4, 20, 20); m[0, 2:5, 2:5] = 1; m[1, 3:6, 3:6] = 1; m[3, 10:12, 10:12] = 1
    o, = MaskToBoxes().run(m, pad=1, smooth=1)
    assert o[2].sum() == 0, "empty frame stays empty"
    assert o[0, 1:7, 1:7].all() and o[0].sum() == 36, "frame 0 joins frame 1's box, padded"
    assert o[3, 9:13, 9:13].all() and o[3].sum() == 16
    print("ok")
