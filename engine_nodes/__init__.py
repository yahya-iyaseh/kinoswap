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


class Prefill:
    """Fill the masked area of each frame with a rough guess of what's behind it (classic inpainting from the edges).
    For removal: the model refines a plausible background instead of inventing something new to put in the gap."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"images": ("IMAGE",), "mask": ("MASK",)}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = "videoswap"

    def run(self, images, mask):
        import cv2, numpy as np
        if mask.dim() == 2: mask = mask[None]
        out = images.clone()
        for i in range(images.shape[0]):
            m = (mask[min(i, len(mask) - 1)].cpu().numpy() > 0.5).astype(np.uint8)
            if not m.any(): continue
            img = (images[i].cpu().numpy() * 255).astype(np.uint8)
            h, w = m.shape
            s = 2 if max(h, w) > 600 else 1  # inpaint at half size: same look, 4x faster; the model redraws it anyway
            small = cv2.inpaint(cv2.resize(img, (w // s, h // s)), cv2.resize(m, (w // s, h // s), interpolation=cv2.INTER_NEAREST), 5, cv2.INPAINT_TELEA)
            fill = cv2.resize(small, (w, h))
            img[m > 0] = fill[m > 0]
            out[i] = torch.from_numpy(img.astype(np.float32) / 255)
        return (out,)


NODE_CLASS_MAPPINGS = {"VideoSwapMaskToBoxes": MaskToBoxes, "VideoSwapPrefill": Prefill}
NODE_DISPLAY_NAME_MAPPINGS = {"VideoSwapMaskToBoxes": "Mask to boxes (Video Swap)", "VideoSwapPrefill": "Prefill hole (Video Swap)"}


if __name__ == "__main__":  # self-check: a moving square becomes boxes; an empty frame stays empty
    m = torch.zeros(4, 20, 20); m[0, 2:5, 2:5] = 1; m[1, 3:6, 3:6] = 1; m[3, 10:12, 10:12] = 1
    o, = MaskToBoxes().run(m, pad=1, smooth=1)
    assert o[2].sum() == 0, "empty frame stays empty"
    assert o[0, 1:7, 1:7].all() and o[0].sum() == 36, "frame 0 joins frame 1's box, padded"
    assert o[3, 9:13, 9:13].all() and o[3].sum() == 16
    img = torch.zeros(2, 20, 20, 3); img[..., 0] = 0.8; img[:, 8:12, 8:12] = 0  # red frame, black hole
    hole = torch.zeros(2, 20, 20); hole[:, 8:12, 8:12] = 1
    f, = Prefill().run(img, hole)
    assert abs(float(f[0, 10, 10, 0]) - 0.8) < 0.05 and float(f[0, 10, 10, 1]) < 0.05, "hole filled from its surroundings"
    print("ok")
