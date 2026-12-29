"""Kinoswap's own engine nodes (linked into ComfyUI/custom_nodes by install.sh)."""
import json
import math
import torch
import torch.nn.functional as F


class MaskToBoxes:
    """Each frame's mask becomes the box around it (joined with the boxes of nearby frames so the edges don't jitter).
    Lets a new object take a different shape than the one it replaces: a tall vase where a short mug was."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"mask": ("MASK",), "pad": ("INT", {"default": 0, "min": 0, "max": 512}),
                             "smooth": ("INT", {"default": 2, "min": 0, "max": 16})},
                "optional": {"aspect": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 20.0, "step": 0.01}),
                             "scale": ("FLOAT", {"default": 1.0, "min": 0.25, "max": 4.0, "step": 0.05})}}

    RETURN_TYPES = ("MASK",)
    FUNCTION = "run"
    CATEGORY = "kinoswap"

    def run(self, mask, pad, smooth, aspect=0.0, scale=1.0):
        """aspect (new object's width / height, 0 = keep) and scale reshape each box around the old one: same centre
        line and same bottom (objects stand on something), at least covering the old object so it is always replaced."""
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
            bw, bh = x1 - x0 + 1, y1 - y0 + 1
            nw, nh = (bw, bw / aspect) if aspect and bw / bh > aspect else ((bh * aspect, bh) if aspect else (bw, bh))
            nw, nh, cx = nw * scale, nh * scale, (x0 + x1 + 1) / 2  # pixel edges: [x0, x1 + 1)
            room = (y1 + 1) * 0.92  # an object taller than the space above the old one's base would be cut off: shrink it
            if nh > room: nw, nh = nw * room / nh, room
            x0, x1 = min(x0, math.floor(cx - nw / 2 + 1e-6)), max(x1, math.ceil(cx + nw / 2 - 1e-6) - 1)
            y0 = min(y0, math.floor(y1 + 1 - nh + 1e-6))
            out[i, max(0, y0 - pad):min(h, y1 + pad + 1), max(0, x0 - pad):min(w, x1 + pad + 1)] = 1
        return (out,)


class Segment:
    """SAM 2 from taps and boxes. prompts: JSON list of {"frame": i, "pos": [[x, y]], "neg": [[x, y]], "box": [x0, y0, x1, y1]}
    in pixels. One image: the first prompt. Video: prompts may sit on any frames; tracking runs forward and backward from
    the first one, so an object that only appears later in the clip can be picked there (empty mask where it's absent)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"sam2_model": ("SAM2MODEL",), "image": ("IMAGE",), "prompts": ("STRING", {"default": "[]"})}}

    RETURN_TYPES = ("MASK",)
    FUNCTION = "run"
    CATEGORY = "kinoswap"

    @staticmethod
    def _np(p):
        import numpy as np
        pts = [*p.get("pos", []), *p.get("neg", [])]
        lab = [1] * len(p.get("pos", [])) + [0] * len(p.get("neg", []))
        box = np.array(p["box"], dtype=np.float32) if p.get("box") else None
        return (np.array(pts, dtype=np.float32) if pts else None), (np.array(lab, dtype=np.int32) if pts else None), box

    def _mask(self, predictor, img, prompt):
        """One frame: SAM 2's mask for the taps / box (bool HxW). One lone tap is ambiguous (part or whole): SAM's best
        guess of three. A remove tap on a thin part (a handle, a hand) barely dents a mask, so each one also selects
        "the part under it" on its own (the best guess that keeps every keep-tap out) and that part is cut away."""
        predictor.set_image(img)
        pts, lab, box = self._np(prompt)
        many = box is None and len(lab) == 1
        masks, scores, _ = predictor.predict(point_coords=pts, point_labels=lab, box=box, multimask_output=many)
        keep = torch.from_numpy(masks[int(scores.argmax())] if masks.ndim == 3 else masks).bool()
        pos = [(int(y), int(x)) for x, y in prompt.get("pos", [])]
        for xy in prompt.get("neg", []):
            p_, l_, _ = self._np({"pos": [xy]})
            ms, sc, _ = predictor.predict(point_coords=p_, point_labels=l_, multimask_output=True)
            ok = [i for i in sc.argsort()[::-1] if not any(ms[i][y, x] for y, x in pos) and ms[i].sum() < keep.sum()]
            if ok: keep &= ~F.max_pool2d(torch.from_numpy(ms[ok[0]]).float()[None, None], 5, 1, 2)[0, 0].bool()
        return keep

    def run(self, sam2_model, image, prompts):
        import importlib
        import comfy.model_management as mm
        model, device = sam2_model["model"], sam2_model["device"]
        prompts = [p for p in json.loads(prompts) if p.get("pos") or p.get("neg") or p.get("box")]
        if not any(p.get("pos") or p.get("box") for p in prompts): raise ValueError("Tap the object (or drag a box around it) first.")
        B, H, W, _ = image.shape
        u8 = lambda i: (image[i].contiguous() * 255).byte().numpy()
        try: model.to(device)
        except Exception: model.model.to(device)
        with torch.inference_mode():
            if sam2_model["segmentor"] == "single_image":
                return (self._mask(model, u8(0), prompts[0]).float()[None],)
            # Video: each tapped frame gets exactly the mask the selection preview showed (same code, image predictor on
            # the video model); frames with only remove taps are refined with SAM's own points. Then tracking runs forward
            # and backward from the first tapped frame, so an object that appears later can be picked where it is.
            pkg = type(model).__module__.rsplit(".", 1)[0]
            image_predictor = importlib.import_module(pkg + ".sam2_image_predictor").SAM2ImagePredictor(model)
            size = model.image_size
            frames = F.interpolate(image.movedim(-1, 1), size=(size, size), mode="bilinear").contiguous()
            state = model.init_state(frames, H, W, device=device)
            at = lambda p: min(max(int(p.get("frame", 0)), 0), B - 1)
            for p in prompts:
                if p.get("pos") or p.get("box"):
                    model.add_new_mask(inference_state=state, frame_idx=at(p), obj_id=1, mask=self._mask(image_predictor, u8(at(p)), p))
            for p in prompts:
                if not (p.get("pos") or p.get("box")):
                    pts, lab, _ = self._np(p)
                    model.add_new_points_or_box(inference_state=state, frame_idx=at(p), obj_id=1, points=pts, labels=lab, clear_old_points=False)
            first = min(at(p) for p in prompts)
            out = torch.zeros(B, H, W)
            for reverse in (False, True):
                if reverse and first == 0: break
                for i, _, logits in model.propagate_in_video(state, start_frame_idx=first, reverse=reverse):
                    out[i] = (logits[0, 0] > 0).float().cpu()
            model.reset_state(state)
        mm.soft_empty_cache()
        return (out,)


_BIREF = {}


class RemoveBackground:
    """BiRefNet (MIT) alpha matte of the main subject. Weights + its model code, pinned and checksummed by the app's
    model manager, live in ComfyUI/models/birefnet. # ponytail: stays loaded (~0.9 GB); unload when memory says so."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",)}}

    RETURN_TYPES = ("MASK",)
    FUNCTION = "run"
    CATEGORY = "kinoswap"

    def run(self, image):
        import folder_paths, comfy.model_management as mm
        from transformers import AutoModelForImageSegmentation
        device = mm.get_torch_device()
        if "m" not in _BIREF:
            d = f"{folder_paths.models_dir}/birefnet"
            _BIREF["m"] = AutoModelForImageSegmentation.from_pretrained(d, trust_remote_code=True, local_files_only=True).eval().float().to(device)
        B, H, W, _ = image.shape
        x = F.interpolate(image.movedim(-1, 1), size=(1024, 1024), mode="bilinear")
        x = (x - torch.tensor([0.485, 0.456, 0.406])[:, None, None]) / torch.tensor([0.229, 0.224, 0.225])[:, None, None]
        with torch.inference_mode():
            a = _BIREF["m"](x.to(device))[-1].sigmoid().float().cpu()
        return (F.interpolate(a, size=(H, W), mode="bilinear")[:, 0],)


NODE_CLASS_MAPPINGS = {"KinoswapMaskToBoxes": MaskToBoxes, "KinoswapSegment": Segment, "KinoswapRemoveBackground": RemoveBackground}
NODE_DISPLAY_NAME_MAPPINGS = {"KinoswapMaskToBoxes": "Mask to boxes (Kinoswap)", "KinoswapSegment": "Segment with taps (Kinoswap)",
                              "KinoswapRemoveBackground": "Remove background (Kinoswap)"}


if __name__ == "__main__":  # self-check: a moving square becomes boxes; an empty frame stays empty
    m = torch.zeros(4, 20, 20); m[0, 2:5, 2:5] = 1; m[1, 3:6, 3:6] = 1; m[3, 10:12, 10:12] = 1
    o, = MaskToBoxes().run(m, pad=1, smooth=1)
    assert o[2].sum() == 0, "empty frame stays empty"
    assert o[0, 1:7, 1:7].all() and o[0].sum() == 36, "frame 0 joins frame 1's box, padded"
    assert o[3, 9:13, 9:13].all() and o[3].sum() == 16
    t = torch.zeros(1, 40, 40); t[0, 20:30, 10:30] = 1  # a wide 20x10 object, replaced by a tall one (aspect 0.5)
    o, = MaskToBoxes().run(t, pad=0, smooth=0, aspect=0.5)
    ys, xs = torch.nonzero(o[0], as_tuple=True)
    assert (int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())) == (2, 29, 10, 29), "taller, same bottom, shrunk to fit under the top"
    o, = MaskToBoxes().run(t, pad=0, smooth=0, scale=1.5)
    ys, xs = torch.nonzero(o[0], as_tuple=True)
    assert int(ys.max()) == 29 and int(xs.min()) == 5 and int(xs.max()) == 34, "bigger around the same centre and bottom"
    print("ok")
